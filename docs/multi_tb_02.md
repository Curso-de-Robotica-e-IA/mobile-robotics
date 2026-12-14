# Orchestration - PoC

## 1. Architecture

```text
                         HOST PC
                ┌──────────────────────┐
                │    Orchestrator      │
                │                      │
                │  Mission Manager     │
                │  Synchronization     │
                │  Global Monitoring   │
                │  Experiment Logger   │
                └──────────┬───────────┘
                           │
              ┌────────────┴────────────┐
              │                         │
       RobotAgent(tb1)           RobotAgent(tb2)
              │                         │
       /tb1/navigate_to_pose     /tb2/navigate_to_pose
              │                         │
             Nav2                      Nav2
              │                         │
             TB1                       TB2
```

- Mission => Orchestrator => RobotAgent => Nav2

## 2. Structure

```text
└── mobile-robotics/
	└── multi_robot_orchestration/
	    ├── mission.py
	    ├── state_machine.py
	    ├── robot_agent.py
	    ├── orchestrator.py
	    └── logger.py
	└── config/
	    └── missions.yaml
```

### Responsabilities
| Componente     | Responsabilidade                                |
| -------------- | ----------------------------------------------- |
| `Mission`      | dizer que TB1 vai para P2_TB1 e TB2 para P2_TB2 |
| `RobotAgent`   | executar sua missão individual                  |
| `StateMachine` | controlar o estado individual                   |
| `Orchestrator` | iniciar TB1/TB2 coordenadamente                 |

### 2.1 `robot_agent.py`
O agente será responsável por:
- action client;
- namespace;
- missão atual;
- estado;
- waypoint atual;
- feedback;
- resultado;
- timestamps.

### 2.2 `orchestrator.py`
O orquestrador não conhece detalhes de navegação. Ele conhece:
- missions
- robots
- synchronization
- experiment lifecycle

## 3. Experimental Matrix
| Teste | TB1    | TB2                      | Objetivo                  |
| ----- | ------ | ------------------------ | ------------------------- |
| T0    | Ready  | Ready                    | Validar infraestrutura    |
| T1    | missão | —                        | Agente individual         |
| T2    | —      | missão                   | Agente individual         |
| T3    | missão | missão                   | Paralelismo               |
| T4    | curta  | longa                    | Conclusão independente    |
| T5    | longa  | longa                    | Missões diferentes        |
| T6    | normal | falha                    | Independência             |
| T7    | falha  | normal                   | Independência reversa     |
| T8    | normal | normal                   | Repetibilidade            |
| T9    | normal | comunicação interrompida | Robustez                  |
| T10   | normal | normal                   | Repetibilidade prolongada |

## 4. Acceptance Criteria
| Critério                             |                           Meta |
| ------------------------------------ | -----------------------------: |
| Missões corretamente atribuídas      |                           100% |
| Comandos enviados ao robô correto    |                           100% |
| Namespace errors                     |                              0 |
| Missões paralelas executadas         |                           100% |
| Estados corretamente registrados     |                           100% |
| Resultados finais registrados        |                           100% |
| Conclusão individual detectada       |                           100% |
| Falha individual detectada           |                           100% |
| Robô não afetado continua após falha |                           100% |
| Experimentos reproduzíveis           |                          ≥ 90% |
| Eventos perdidos                     | 0 ou previamente quantificados |

## 5. Hipotesis

- H1: Um orquestrador centralizado é capaz de distribuir e coordenar missões independentes para múltiplos TurtleBots, mantendo estados, comandos, feedbacks e resultados associados individualmente a cada robô, de modo que a conclusão ou falha de um robô não interfira na execução dos demais.
- RQ: To what extent can a centralized orchestrator independently manage concurrent navigation missions executed by multiple TurtleBots?
