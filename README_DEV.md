# Guia de desenvolvimento

Este documento descreve a arquitetura e as decisões internas do A-Maze-ing.
Ele complementa o [README principal](README.md), que cobre a execução e o uso
do programa.

## Visão geral

O programa tem duas partes com responsabilidades diferentes:

1. A aplicação lê e valida a configuração, gera e exibe o labirinto e grava o
   arquivo de saída.
2. O módulo `mazegen.py` é independente da aplicação: contém a estrutura do
   labirinto, a geração, a busca de caminho e a serialização. É essa parte que
   pode ser reutilizada por outro projeto.

Fluxo de execução:

```text
config.txt
    |
    v
a_maze_ing.parse_config() ---> Config
                                  |
                                  v
                            menu(config)
                                  |
                                  v
                    MazeGenerator.generate()
                      |               |
                  grid/blocked      solve()
                      |               |
                      +-------+-------+
                              |
                  write_output() + render_ascii()
```

## Módulos e responsabilidades

| Arquivo | Responsabilidade |
| --- | --- |
| `a_maze_ing.py` | Ponto de entrada, parser/validador de configuração e tradução de erros em mensagens de CLI. |
| `config.py` | Dataclass imutável `Config`, usada para transportar opções já validadas. |
| `menu.py` | Criação de labirintos, renderização ASCII, sementes e ciclo de interação. |
| `color.py` | Seleção de uma cor ANSI para as paredes. |
| `mazegen.py` | Geração, solução, estrutura em memória e gravação do formato hexadecimal. |

`pyproject.toml` empacota apenas `mazegen.py` como módulo `mazegen`. Assim, o
pacote reutilizável não depende do parser, do menu nem de arquivos da
aplicação. O gerador usa somente a biblioteca padrão do Python.

## Arquivos a entregar

Na raiz do repositório Git devem permanecer os seguintes arquivos:

| Arquivo | Finalidade |
| --- | --- |
| `a_maze_ing.py` | Ponto de entrada exigido pelo subject. |
| `config.py` | Representação tipada da configuração já validada. |
| `menu.py` | Renderização ASCII e interações do menu. |
| `color.py` | Paleta ANSI das paredes do labirinto. |
| `mazegen.py` | Módulo reutilizável de geração, resolução e saída. |
| `config.txt` | Configuração padrão do projeto. |
| `README.md` | Documentação principal exigida pelo subject. |
| `LICENSE.md` | Licença que permite reutilização e redistribuição. |
| `pyproject.toml` | Metadados e configuração do pacote `mazegen`. |
| `Makefile` | Automação de instalação, execução, debug, limpeza e lint. |
| `mazegen-*.tar.gz` | Artefato de distribuição do pacote. |
| `mazegen-*.whl` | Wheel instalável do pacote. |

Arquivos temporários, ambientes virtuais, caches e diretórios `build/` ou
`dist/` não são entregáveis; use `make clean` para removê-los antes da
submissão. Os dois artefatos `mazegen-*` devem ser reconstruídos a partir das
fontes e deixados na raiz do repositório.

## Modelo de dados e coordenadas

O grid é uma lista de `height` linhas, cada uma com `width` células:

```python
grid[row][column]  # inteiro de 0 a 15
```

Cada inteiro é uma máscara de paredes fechadas:

| Constante | Bit | Direção | Vizinho |
| --- | ---: | --- | --- |
| `NORTH` | 1 | Norte | `(row - 1, column)` |
| `EAST` | 2 | Leste | `(row, column + 1)` |
| `SOUTH` | 4 | Sul | `(row + 1, column)` |
| `WEST` | 8 | Oeste | `(row, column - 1)` |

Bit `1` significa parede fechada; bit `0` significa passagem. Por exemplo,
`0xA` (`1010` em binário) tem as paredes Leste e Oeste fechadas. Uma célula
inicial tem todas as paredes fechadas (`NORTH | EAST | SOUTH | WEST`, ou
`0xF`).

Há duas ordens de coordenadas no projeto:

- Configuração e rodapé do arquivo: `(x, y)`.
- Código interno: `(row, column)`, equivalente a `(y, x)`.

`parse_config()` faz a conversão para a ordem interna. `write_output()` faz a
conversão inversa no rodapé. Ao alterar qualquer uma dessas fronteiras,
preserve explicitamente essa troca.

## Geração do labirinto

### Inicialização e máscara “42”

`MazeGenerator.__post_init__()` rejeita dimensões não positivas, inicializa um
`random.Random(seed)`, cria o grid fechado e começa com `blocked` vazio.

Em cada chamada de `generate()`:

1. O grid volta ao estado fechado.
2. Se `draw_42=True`, `_mask_42()` posiciona a máscara de células bloqueadas no
   centro. A máscara tem 5 linhas e 7 colunas; o código exige pelo menos duas
   células de margem e a omite quando a largura é menor que 9 ou a altura
   menor que 7, imprimindo um erro em `stderr`.
3. `_generate_perfect()` percorre as células não bloqueadas.
4. Se `perfect=False`, `_braid()` e `_add_loops()` modificam a árvore gerada.

As células de `blocked` são tratadas como visitadas durante a geração e não
são escavadas. Elas permanecem com o valor `0xF`. A aplicação sempre ativa
`draw_42`; a classe `MazeGenerator`, por outro lado, usa `False` por padrão.

### Backtracker iterativo

`_generate_perfect()` implementa o recursive backtracker sem recursão de
Python:

1. Escolhe a primeira célula disponível e a marca como visitada.
2. Mantém o caminho atual numa pilha explícita.
3. Para a célula no topo, escolhe aleatoriamente um vizinho dentro do grid que
   ainda não foi visitado.
4. `_carve()` abre a parede entre as células e a parede oposta do vizinho,
   marca o vizinho e o empilha.
5. Se não houver vizinhos disponíveis, remove a célula do topo e continua o
   backtracking.

Cada nova célula é ligada por uma única aresta à parte já visitada. Portanto,
quando a região navegável é conectada, o resultado é uma árvore: existe um
único caminho entre quaisquer duas células dessa região e o número de ciclos
é zero.

`_carve()` é o ponto central para abrir passagens. Qualquer novo algoritmo que
abra paredes deve preservar a simetria entre os dois lados da passagem. As
rotinas atuais chamam `_carve()` apenas quando o vizinho está dentro dos
limites.

### Modo Pac-Man

`perfect=False` mantém a árvore como base e aplica duas etapas:

- `_braid()` procura células com grau 1 (um corredor aberto) e abre uma parede
  interna elegível para reduzir becos sem saída. Paredes que levariam para
  fora do grid ou para uma célula bloqueada não são elegíveis.
- `_add_loops(MIN_LOOPS)` abre paredes internas aleatórias até que a contagem
  de ciclos seja pelo menos `MIN_LOOPS`, atualmente 2. Se não houver mais
  paredes elegíveis, a rotina termina.
- Antes de abrir qualquer parede nessas duas etapas, `_safe_to_open()` simula
  a abertura e rejeita o candidato caso ela produza um bloco aberto `3x3`.
  O bloco é considerado aberto somente quando todas as paredes internas entre
  suas nove células estão abertas e nenhuma célula bloqueada pelo padrão
  pertence ao bloco.

O grau é calculado por `_passage_count()`. `_loops()` usa a relação de grafos
`E - V + 1`, em que `E` é o número de passagens abertas (cada aresta contada
uma vez) e `V` é o número de células não bloqueadas. Essa interpretação
pressupõe uma única componente conectada.

Abrir uma passagem não desconecta o grafo nem reduz o grau de nenhuma célula.
Quando as extremidades já pertencem à mesma componente, cada nova passagem
adiciona um ciclo independente.

Essa validação evita tanto um bloco `3x3` quanto áreas maiores que contenham
um bloco `3x3` totalmente aberto. `2x3` e `3x2` continuam permitidas porque
não formam todas as nove células internas abertas de um quadrado `3x3`.

## Solução e serialização

`solve(entry, exit)` percorre o grid com busca em largura (BFS), usando uma
fila `deque`. A BFS encontra um caminho com o menor número de movimentos.
`parent` registra a célula anterior e a letra do movimento; a busca reconstrói
o resultado ao chegar à saída. O retorno é uma string com `N`, `E`, `S`, `W`;
se entrada e saída forem a mesma célula, o caminho é vazio.

`write_output()` produz:

1. Uma linha por linha do grid, com um dígito hexadecimal maiúsculo por célula.
2. Uma linha em branco.
3. Entrada em `x,y`.
4. Saída em `x,y`.
5. Caminho mais curto.

O arquivo termina com uma nova linha. A validação de limites é feita pelo
parser para o fluxo da aplicação; `solve()` também verifica se entrada e saída
estão dentro do grid.

## Aplicação e interação

`parse_config()` lê pares `KEY=VALUE`, ignora linhas vazias e comentários,
verifica chaves obrigatórias e valida dimensões, coordenadas, booleano e seed.
O resultado é um `Config` congelado.

`main()` exige exatamente um argumento além do nome do script. Erros de
configuração, arquivo ausente, valores inválidos e falhas de I/O são exibidos
com uma mensagem simples e código de saída diferente de zero.

`menu()` usa a seed de `config.txt` na primeira geração quando ela existe.
Cada regeneração cria uma nova seed aleatória. `_new_maze()` agora concentra
geração, rejeição de entrada/saída sobre a máscara “42” e gravação do arquivo;
assim, a saída é atualizada tanto na inicialização quanto na opção de
regenerar.

`render_ascii()` desenha as bordas usando as paredes Leste e Sul de cada
célula; as bordas Norte e Oeste já são representadas pelas linhas anteriores
ou pela borda inicial. Entrada, saída, células bloqueadas e caminho são
renderizados como conteúdos das células. `Color` fornece apenas as sequências
ANSI usadas para colorir as paredes.

## Reprodutibilidade

Uma instância nova de `MazeGenerator` com os mesmos parâmetros e a mesma seed
produz o mesmo resultado. O estado do gerador aleatório pertence à instância:
chamar `generate()` repetidamente no mesmo objeto avança esse estado e não
reinicia a sequência. Para repetir exatamente uma geração, crie uma nova
instância com a mesma seed.

## Pontos de extensão

- **Novo parâmetro de configuração:** atualize `MANDATORY_KEYS` se obrigatório,
  a dataclass `Config`, `parse_config()`, a chamada correspondente no menu e a
  documentação da configuração no README principal.
- **Nova estratégia de geração:** mantenha a interface de `MazeGenerator`,
  reutilize `_carve()` para preservar paredes espelhadas e mantenha
  `solve()`/`write_output()` independentes do algoritmo.
- **Nova regra de abertura de parede:** centralize a elegibilidade num helper
  e valide a regra local antes de alterar os dois bits.
- **Mudança no formato do arquivo:** concentre-a em `write_output()` e
  atualize também a documentação do formato; o formato é parte da interface
  entre o programa e ferramentas externas.
- **Nova interação ou desenho:** mantenha a lógica de terminal em `menu.py`;
  não a introduza em `mazegen.py`, que é o módulo reutilizável.

## Desenvolvimento e validação

Use Python 3.10 ou posterior. Os comandos principais estão no [Makefile](Makefile):

```bash
make install
make lint
make run
make build
```

`make build` cria wheel e source archive em `dist/` e copia ambos para a raiz,
conforme a entrega do subject. `make clean` remove caches, `build/`, `dist/` e
metadados temporários, mas mantém os arquivos de pacote na raiz.

O subject recomenda testes para o desenvolvimento e informa que eles não são
entregues nem avaliados. Esta versão limpa não inclui scripts de teste. Durante
alterações no gerador, valide pelo menos: coerência das paredes vizinhas,
conectividade, células “42” fechadas, caminho entrada-saída, reprodutibilidade
por seed e os requisitos específicos do modo perfeito ou Pac-Man. O
`maze_analyzer.py` fornecido pelo subject pode ser usado localmente como
oráculo, mas não faz parte deste repositório.
