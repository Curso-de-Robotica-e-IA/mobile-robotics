Esse é o `orchestrator.py`, o nó ROS 2 que comanda os dois TurtleBots (TB1 e TB2) no Cenário 1 (missões independentes em paralelo). Aqui vai o passo a passo do que ele faz:

## 1. Configuração (topo do arquivo)

- `ROBOT_CONFIGS`: uma lista com um dicionário por robô — nome, tópico de comando (`/tbX/cmd_vel`), tópico de odometria (`/tbX/odom`), distância alvo (1.0 m) e velocidade (0.1 m/s). Para adicionar um TB3, bastaria colocar mais um item aqui.
- `CONTROL_PERIOD = 0.05`: o loop de controle roda a 20 Hz.
- `ODOM_TIMEOUT_SEC = 10.0`: se depois de 10s algum robô não mandou odometria, o nó avisa (ajuda a pegar erro de namespace).
- `CSV_LOG_DIR = os.path.expanduser('/logs')`: pasta onde o CSV de log é salvo (aqui `/logs`, um caminho absoluto — o `expanduser` não faz nada nesse caso porque não começa com `~`).

## 2. Classe `RobotMission` — controla UM robô

Cada robô vira um objeto independente com:
- **Publisher** de `Twist` no seu `cmd_vel`.
- **Subscriber** de `Odometry` no seu `odom`.
- `_odom_callback`: guarda a posição atual (x, y) e, na primeira mensagem recebida, salva como posição inicial (x0, y0).
- `distance_traveled()`: distância euclidiana percorrida desde o início (`hypot(x-x0, y-y0)`) — funciona mesmo que o robô ande na diagonal.
- `step(now)`: a cada ciclo, decide se o robô já andou a distância alvo:
  - se **ainda não chegou**, publica velocidade linear constante (anda "para frente" na direção em que já estava apontado);
  - se **já chegou**, publica um comando de parada e marca `done = True`, logando a distância final e o tempo gasto.

## 3. Classe `MultiRobotOrchestrator` — o nó principal

**No `__init__`:**
- Cria uma `RobotMission` para cada robô da lista de config.
- Abre o arquivo CSV (`multi_robot_log_<timestamp>.csv` dentro de `/logs`) e escreve o cabeçalho.
- Cria o timer de 20 Hz que chama `control_loop`.

**No `control_loop` (chamado 20x por segundo), a lógica é:**

1. **Espera odometria de todos os robôs.** Se algum ainda não publicou nada, o loop retorna sem fazer nada (e avisa depois de 10s se continuar faltando).
2. **Sincroniza o início:** só na primeira vez que todos têm odometria, loga o início da missão e guarda a separação inicial entre os robôs e o instante `t=0` para o CSV.
3. **Executa um passo de cada robô** (`m.step(now)`) — isso é o que faz TB1 e TB2 se moverem, cada um seguindo sua própria lógica, sem depender um do outro.
4. **Grava uma linha no CSV para cada robô** (posição, distância percorrida, comando enviado, separação entre os dois) — respeitando a taxa configurada (`CSV_LOG_RATE_HZ`).
5. **Loga a separação entre os robôs** a cada 1 segundo, para acompanhar em tempo real que eles estão se afastando.
6. **Sincroniza o fim:** quando **todos** os robôs terminam (`done=True`), o nó para tudo, imprime um resumo (distância e tempo de cada robô, separação inicial→final) e chama `rclpy.shutdown()`, encerrando o processo sozinho.

## 4. `_separation()`

Calcula a distância atual entre TB1 e TB2 (primeiro e segundo item da lista) — é a métrica que comprova visualmente/numericamente que eles estão se afastando progressivamente.

## 5. `stop_all()` / `destroy_node()`

Garantem que, seja no fim normal da missão ou num `Ctrl+C`, os dois robôs recebam comando de parada e o arquivo CSV seja fechado corretamente (sem perder dados).

## 6. `main()`

Fluxo padrão de um nó ROS 2: inicializa (`rclpy.init`), roda (`rclpy.spin`), trata `Ctrl+C`, e garante parada + fechamento do CSV no `finally`.

---

**Resumindo:** é um orquestrador que trata cada TurtleBot como uma missão independente (posição própria, tópicos próprios, critério de parada próprio), mas sincroniza o início (espera todos ficarem prontos) e o fim (só encerra quando todos terminam) — exatamente o que o Cenário 1 pede — e ao mesmo tempo grava tudo em CSV para vocês analisarem depois no notebook.