Estou desenvolvendo um experimento de orquestração multi-robô utilizando dois TurtleBot 4 reais, ROS 2 Humble e Nav2.

Já possuo uma infraestrutura funcional na qual:

- TB1 e TB2 estão conectados à mesma rede Wi-Fi;
- cada robô possui seu próprio namespace:
  - /tb1
  - /tb2
- os dois robôs possuem tópicos ROS 2 independentes;
- já validei comunicação ROS 2 entre os robôs e com o computador host;
- os tópicos de navegação, como /tb1/cmd_vel, /tb2/cmd_vel, /tb1/odom e /tb2/odom, estão disponíveis;
- cada robô consegue executar navegação utilizando Nav2;
- já tenho uma rota indoor previamente definida e reproduzível;
- já trabalhei com coleta de dados de navegação, incluindo pose, odometria, velocidade linear, velocidade angular, waypoint e distância restante;
- o objetivo neste momento NÃO é realizar um estudo complexo de cooperação entre robôs, mas construir uma prova de conceito sólida de ORQUESTRAÇÃO MULTI-ROBÔ.

Quero projetar o seguinte cenário:

# CENÁRIO 1 — ORQUESTRAÇÃO DE DOIS ROBÔS

O sistema deverá possuir um ORQUESTRADOR CENTRAL responsável por gerenciar dois robôs simultaneamente.

O cenário deve demonstrar:

1. Missões independentes executadas em paralelo
   - TB1 recebe uma missão;
   - TB2 recebe outra missão;
   - as duas missões são executadas simultaneamente;
   - cada robô deve seguir sua própria rota/waypoints.

2. Distribuição de tarefas
   - o orquestrador deve receber um conjunto de missões;
   - deve associar cada missão a um robô;
   - deve enviar os comandos de navegação para o robô correspondente.

3. Monitoramento do estado
   O orquestrador deve acompanhar individualmente o estado de cada robô, por exemplo:

   - IDLE
   - ASSIGNED
   - STARTING
   - NAVIGATING
   - WAITING
   - COMPLETED
   - FAILED

   O estado de TB1 não pode interferir no estado de TB2.

4. Independência dos namespaces
   Demonstrar explicitamente que:

   - comandos enviados ao /tb1 afetam apenas o TB1;
   - comandos enviados ao /tb2 afetam apenas o TB2;
   - sensores e estados são associados ao robô correto;
   - não existem colisões de tópicos ou ambiguidades de namespace.

5. Sincronização
   O orquestrador deve controlar o início das missões.

   Exemplo:

   - preparar TB1;
   - preparar TB2;
   - verificar se ambos estão prontos;
   - iniciar as duas missões;
   - acompanhar ambas em paralelo;
   - detectar individualmente quando cada missão termina;
   - detectar falhas individualmente;
   - encerrar o experimento somente quando as missões tiverem terminado ou falhado.

6. Monitoramento em tempo real

   O orquestrador deve produzir logs semelhantes a:

   [ORCHESTRATOR] Mission assigned: M1 -> TB1
   [ORCHESTRATOR] Mission assigned: M2 -> TB2
   [ORCHESTRATOR] TB1: READY
   [ORCHESTRATOR] TB2: READY
   [ORCHESTRATOR] Starting mission M1 on TB1
   [ORCHESTRATOR] Starting mission M2 on TB2
   [ORCHESTRATOR] TB1: NAVIGATING
   [ORCHESTRATOR] TB2: NAVIGATING
   [ORCHESTRATOR] TB1: WAYPOINT 1/3
   [ORCHESTRATOR] TB2: WAYPOINT 1/3
   ...
   [ORCHESTRATOR] TB1: COMPLETED
   [ORCHESTRATOR] TB2: COMPLETED
   [ORCHESTRATOR] All missions completed

7. Tratamento de falhas

   O cenário deve incluir pelo menos um teste no qual um robô apresente uma falha ou interrupção.

   Por exemplo:

   - TB1 conclui normalmente;
   - TB2 perde a missão ou é interrompido;
   - o orquestrador deve detectar que TB2 falhou;
   - TB1 deve continuar funcionando normalmente;
   - o estado final deve registrar:
     TB1 = COMPLETED
     TB2 = FAILED

   O objetivo é demonstrar que uma falha em um robô não derruba automaticamente o gerenciamento do outro.

# ARQUITETURA DESEJADA

Quero uma arquitetura semelhante a:

                    ORCHESTRATOR
                         |
             +-----------+-----------+
             |                       |
          TB1 /tb1                TB2 /tb2
             |                       |
          Nav2                    Nav2
             |                       |
          Route 1                 Route 2

O computador host deverá executar o orquestrador.

O orquestrador deve possuir uma abstração de "Robot" ou "RobotAgent", evitando escrever lógica duplicada para TB1 e TB2.

Por exemplo, conceitualmente:

RobotAgent("tb1")
RobotAgent("tb2")

Cada agente deve encapsular:

- namespace;
- identificação do robô;
- missão atual;
- estado atual;
- action client de navegação;
- feedback de navegação;
- resultado da missão;
- timestamps;
- informações relevantes de monitoramento.

# MISSÕES

Quero utilizar inicialmente missões simples e independentes.

Por exemplo:

Mission M1:
    Robot: TB1
    Route: START -> MIDPOINT -> GOAL_A

Mission M2:
    Robot: TB2
    Route: START -> MIDPOINT -> GOAL_B

As rotas podem ser diferentes ou utilizar segmentos diferentes do mesmo mapa.

Não quero introduzir ainda:

- cooperação física;
- compartilhamento de tarefas em tempo real;
- planejamento conjunto;
- negociação entre robôs;
- prevenção sofisticada de colisões;
- swarm robotics;
- task allocation dinâmica complexa.

Esses recursos serão etapas futuras.

# OBJETIVO CIENTÍFICO DA PROVA DE CONCEITO

O experimento deve demonstrar experimentalmente que a infraestrutura possui capacidade de:

1. controlar dois robôs simultaneamente;
2. manter missões independentes;
3. manter estados independentes;
4. enviar comandos corretamente para cada namespace;
5. monitorar feedback de cada robô;
6. detectar conclusão individual;
7. detectar falha individual;
8. sincronizar o início das missões;
9. sincronizar o encerramento do experimento;
10. registrar toda a execução para análise posterior.

Quero que você trate isso como uma PROVA DE CONCEITO DE ORQUESTRAÇÃO, e não ainda como um estudo de colaboração multi-robô.

# MÉTRICAS

Sugira métricas objetivas para validar a PoC.

Quero separar as métricas em:

A. Métricas de orquestração
- tempo entre assignment e start;
- tempo de resposta do orquestrador;
- tempo total da missão;
- tempo de detecção de conclusão;
- tempo de detecção de falha;
- percentual de missões corretamente atribuídas;
- percentual de missões concluídas;
- número de comandos enviados ao robô errado;
- número de conflitos de namespace;
- quantidade de eventos perdidos.

B. Métricas de navegação
- sucesso da missão;
- erro de trajetória;
- distância percorrida;
- tempo de navegação;
- velocidade média;
- velocidade máxima;
- erro de heading;
- número de waypoints alcançados.

C. Métricas de independência
- TB1 continua executando quando TB2 falha;
- TB2 continua executando quando TB1 falha;
- ausência de interferência entre comandos;
- correspondência correta entre namespace, missão e robô.

# MATRIZ EXPERIMENTAL

Proponha uma matriz de testes progressiva.

Eu gostaria de começar com:

TESTE 1 — Execução sequencial
    TB1 executa missão.
    Depois TB2 executa missão.

TESTE 2 — Execução paralela
    TB1 e TB2 iniciam simultaneamente.
    Ambos executam missões independentes.

TESTE 3 — Missões diferentes
    TB1 e TB2 recebem rotas diferentes.

TESTE 4 — Conclusão em tempos diferentes
    Um robô termina antes do outro.

TESTE 5 — Falha de um robô
    Um robô falha/interrompe.
    O outro continua.

TESTE 6 — Repetibilidade
    Repetir o cenário paralelo várias vezes e verificar se o comportamento do orquestrador é consistente.

Sugira outros testes importantes que sejam necessários para considerar a PoC validada.

# ESTRUTURA DE SOFTWARE

Proponha uma estrutura de repositorio similar a essa:

mobile_robotics/
    └── multi_robot_orchestration/
     ├── __init__.py
     ├── orchestrator.py
     ├── robot_agent.py
     ├── mission.py
    ├── state_machine.py
    └── logger.py
    ├── config/
      └── missions.yaml
    └── scripts/

Avalie se essa estrutura é adequada e simplifique caso algum componente seja desnecessário.

# MISSÕES CONFIGURÁVEIS

Quero evitar hardcode de TB1/TB2 e coordenadas dentro do código.

Sugira um YAML semelhante a:

robots:
  tb1:
    namespace: /tb1

  tb2:
    namespace: /tb2

missions:
  mission_tb1:
    robot: tb1
    waypoints:
      - x: ...
        y: ...
        yaw: ...

  mission_tb2:
    robot: tb2
    waypoints:
      - x: ...
        y: ...
        yaw: ...

O orquestrador deverá carregar essa configuração.

# EVIDÊNCIAS EXPERIMENTAIS

Também quero definir claramente quais evidências devem ser coletadas para afirmar que a PoC foi bem-sucedida.

Sugira:

- logs do orquestrador;
- rosbag2;
- timestamps;
- estados dos robôs;
- feedback do Nav2;
- cmd_vel;
- odom;
- amcl_pose;
- resultado das missões;
- vídeos, se necessário;
- gráficos pós-experimento.

Quero uma proposta de estrutura para os logs, por exemplo:

timestamp
robot_id
namespace
mission_id
state
event
position_x
position_y
velocity
waypoint
distance_remaining
mission_result

# CRITÉRIO DE SUCESSO

Defina critérios objetivos para considerar a prova de conceito aprovada.

Por exemplo:

- 100% das missões são atribuídas ao robô correto;
- 100% dos comandos são enviados ao namespace correto;
- TB1 e TB2 conseguem navegar simultaneamente;
- os estados dos dois robôs são monitorados independentemente;
- a conclusão de um robô não interfere no outro;
- a falha de um robô não impede o outro de continuar;
- todas as transições de estado são registradas;
- todas as missões possuem resultado final;
- o experimento é repetível.

# RESULTADO ESPERADO

Quero que você produza uma especificação completa da PoC contendo:

1. Objetivo do experimento;
2. Hipótese/questão experimental;
3. Arquitetura do sistema;
4. Fluxo de execução;
5. Máquina de estados;
6. Modelo de missão;
7. Estrutura do pacote ROS 2;
8. Estrutura do YAML;
9. Código recomendado para o orquestrador;
10. Código do RobotAgent;
11. Estratégia de monitoramento;
12. Estratégia de sincronização;
13. Tratamento de falhas;
14. Estratégia de logging;
15. Matriz experimental;
16. Métricas;
17. Critérios de sucesso;
18. Procedimento passo a passo para executar no simulador;
19. Procedimento passo a passo para executar nos dois TurtleBots reais;
20. Evidências que devem ser coletadas;
21. Como analisar os resultados;
22. Como transformar essa PoC posteriormente em cenários mais elaborados de colaboração multi-robô.

IMPORTANTE:

Primeiro quero uma implementação mínima, robusta e experimentalmente verificável que prove:

"Um orquestrador central consegue gerenciar dois TurtleBots simultaneamente, distribuindo missões independentes, monitorando seus estados e mantendo a execução de cada robô independente das ações e falhas do outro."

Depois dessa PoC estar funcionando, quero evoluir gradualmente para integração com os experimentos de conectividade sem fio/BLE.
