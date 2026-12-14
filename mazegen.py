import random
import sys
from collections import deque
from dataclasses import dataclass

NORTH, EAST, SOUTH, WEST = 1, 2, 4, 8

MIN_LOOPS = 2

_DIRECTIONS: tuple[tuple[int, int, int], ...] = (
    (NORTH, -1, 0), (EAST, 0, 1), (SOUTH, 1, 0), (WEST, 0, -1),
)

MASK_42: tuple[tuple[int, ...], ...] = (
    (1, 0, 1, 0, 1, 1, 1),
    (1, 0, 1, 0, 0, 0, 1),
    (1, 1, 1, 0, 1, 1, 1),
    (0, 0, 1, 0, 1, 0, 0),
    (0, 0, 1, 0, 1, 1, 1),
)


@dataclass
class MazeGenerator:
    """Generate a perfect or Pac-Man maze as a grid of wall bitmasks."""

    width: int
    height: int
    seed: int | None = None
    draw_42: bool = False
    perfect: bool = True

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("maze width and height must be positive")
        self._rng: random.Random = random.Random(self.seed)
        self._reset_grid()
        self.blocked: set[tuple[int, int]] = set()

    def _reset_grid(self) -> None:
        """Restore every cell to its fully walled initial state."""
        all_walls = NORTH | EAST | SOUTH | WEST
        self.grid: list[list[int]] = [
            [all_walls for _ in range(self.width)]
            for _ in range(self.height)
        ]

    def generate(self) -> list[list[int]]:
        """Carve a maze and return the grid.

        A perfect maze (spanning tree) when ``perfect`` is true. Otherwise the
        tree gets braided and extra walls are opened until it has at least
        ``MIN_LOOPS`` independent routes.
        """
        self._reset_grid()
        self.blocked = self._mask_42() if self.draw_42 else set()
        self._generate_perfect()
        if not self.perfect:
            self._braid()
            self._add_loops(MIN_LOOPS)
        return self.grid

    def _mask_42(self) -> set[tuple[int, int]]:
        """Return the "42" cells, or an empty set if the maze is too small."""
        mask_h, mask_w = len(MASK_42), len(MASK_42[0])
        if self.height < mask_h + 2 or self.width < mask_w + 2:
            print("Error: the maze is too small for the '42' pattern; "
                  "the pattern is omitted.", file=sys.stderr)
            return set()
        start_r = (self.height - mask_h) // 2
        start_c = (self.width - mask_w) // 2
        return {(start_r + r, start_c + c)
                for r, row in enumerate(MASK_42)
                for c, value in enumerate(row) if value}

    def _unvisited_neighbours(
        self, r: int, c: int, visited: list[list[bool]]
    ) -> list[tuple[int, int, int]]:
        """In-grid neighbours not yet visited, with the wall bit between."""
        out = []
        for nr, nc, side in ((r - 1, c, NORTH), (r, c + 1, EAST),
                             (r + 1, c, SOUTH), (r, c - 1, WEST)):
            if 0 <= nr < self.height and 0 <= nc < self.width \
               and not visited[nr][nc]:
                out.append((nr, nc, side))
        return out

    def _carve(self, r: int, c: int, side: int) -> None:
        """Open the wall on our side and the mirror side of the neighbour."""
        self.grid[r][c] &= ~side
        if side == NORTH:
            self.grid[r - 1][c] &= ~SOUTH
        elif side == SOUTH:
            self.grid[r + 1][c] &= ~NORTH
        elif side == EAST:
            self.grid[r][c + 1] &= ~WEST
        else:
            self.grid[r][c - 1] &= ~EAST

    def _generate_perfect(self) -> None:
        """Iterative backtracker, skipping the cells blocked by the "42"."""
        visited = [[False] * self.width for _ in range(self.height)]
        for r, c in self.blocked:
            visited[r][c] = True
        start = next(((r, c) for r in range(self.height)
                      for c in range(self.width) if not visited[r][c]), None)
        if start is None:
            return
        stack = [start]
        visited[start[0]][start[1]] = True
        while stack:
            r, c = stack[-1]
            choices = self._unvisited_neighbours(r, c, visited)
            if not choices:
                stack.pop()  # backtrack
                continue
            nr, nc, side = self._rng.choice(choices)
            self._carve(r, c, side)
            visited[nr][nc] = True
            stack.append((nr, nc))

    def _passage_count(self, r: int, c: int) -> int:
        """Number of open walls of a cell (its graph degree)."""
        return sum(1 for side, _, _ in _DIRECTIONS
                   if not self.grid[r][c] & side)

    def _openable_walls(self, r: int, c: int) -> list[int]:
        """Closed walls of a cell that face an in-grid, non-blocked cell."""
        out = []
        for side, dr, dc in _DIRECTIONS:
            nr, nc = r + dr, c + dc
            if self.grid[r][c] & side and 0 <= nr < self.height \
               and 0 <= nc < self.width and (nr, nc) not in self.blocked:
                out.append(side)
        return out

    def _braid(self) -> None:
        """Open one wall in every real dead-end so it gains a second route."""
        for r in range(self.height):
            for c in range(self.width):
                if (r, c) in self.blocked or self._passage_count(r, c) != 1:
                    continue
                openable = self._openable_walls(r, c)
                safe = [side for side in openable
                        if self._safe_to_open(r, c, side)]
                if safe:
                    self._carve(r, c, self._rng.choice(safe))

    def _has_open_3x3(self) -> bool:
        """Return whether a 3x3 block is fully open."""
        for r in range(self.height - 2):
            for c in range(self.width - 2):
                cells = [(r + dr, c + dc)
                         for dr in range(3) for dc in range(3)]
                if any(cell in self.blocked for cell in cells):
                    continue
                for row, col in cells:
                    if row + 1 < r + 3:
                        if self.grid[row][col] & SOUTH:
                            break
                    if col + 1 < c + 3:
                        if self.grid[row][col] & EAST:
                            break
                else:
                    return True
        return False

    def _safe_to_open(self, r: int, c: int, side: int) -> bool:
        """Check a wall opening without creating a 3x3 open block."""
        dr, dc = 0, 0
        if side == NORTH:
            dr = -1
        elif side == EAST:
            dc = 1
        elif side == SOUTH:
            dr = 1
        else:
            dc = -1
        nr, nc = r + dr, c + dc
        old_source = self.grid[r][c]
        old_neighbour = self.grid[nr][nc]
        self._carve(r, c, side)
        unsafe = self._has_open_3x3()
        self.grid[r][c] = old_source
        self.grid[nr][nc] = old_neighbour
        return not unsafe

    def _loops(self) -> int:
        """Independent cycles: edges - nodes + 1 over the open cells."""
        nodes = self.width * self.height - len(self.blocked)
        edges = sum(self._passage_count(r, c)
                    for r in range(self.height)
                    for c in range(self.width)) // 2
        return edges - nodes + 1

    def _add_loops(self, minimum: int) -> None:
        """Open random interior walls until there are enough loops."""
        while self._loops() < minimum:
            walls = [(r, c, side)
                     for r in range(self.height)
                     for c in range(self.width)
                     if (r, c) not in self.blocked
                     for side in self._openable_walls(r, c)
                     if self._safe_to_open(r, c, side)]
            if not walls:
                return
            self._carve(*self._rng.choice(walls))

    def solve(self, entry: tuple[int, int], exit: tuple[int, int]) -> str:
        """Return the shortest entry-to-exit path as N, E, S, W letters."""
        for label, (row, col) in (("entry", entry), ("exit", exit)):
            if not (0 <= row < self.height and 0 <= col < self.width):
                message = f"{label} {row, col} is outside the maze bounds"
                raise ValueError(message)
        moves = ((NORTH, -1, 0, "N"), (EAST, 0, 1, "E"),
                 (SOUTH, 1, 0, "S"), (WEST, 0, -1, "W"))
        parent: dict[tuple[int, int], tuple[tuple[int, int], str]] = {}
        seen = {entry}
        queue: deque[tuple[int, int]] = deque([entry])
        while queue:
            cell = queue.popleft()
            if cell == exit:
                letters: list[str] = []
                while cell != entry:
                    cell, letter = parent[cell]
                    letters.append(letter)
                return "".join(reversed(letters))
            for bit, dr, dc, letter in moves:
                nxt = (cell[0] + dr, cell[1] + dc)
                if not (0 <= nxt[0] < self.height
                        and 0 <= nxt[1] < self.width):
                    continue
                if self.grid[cell[0]][cell[1]] & bit or nxt in seen:
                    continue
                seen.add(nxt)
                parent[nxt] = (cell, letter)
                queue.append(nxt)
        raise ValueError(f"no path from {entry} to {exit}")

    def write_output(self, path: str, entry: tuple[int, int],
                     exit: tuple[int, int]) -> None:
        """Write the hex grid and the entry/exit/path footer to path."""
        rows = ["".join(f"{cell:X}" for cell in row) for row in self.grid]
        path_text = self.solve(entry, exit)
        footer = f"{entry[1]},{entry[0]}\n{exit[1]},{exit[0]}\n{path_text}\n"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(rows) + "\n\n" + footer)
