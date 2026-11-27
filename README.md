# Simulador de CLP: esteira de embalagem

Simulação em Python de um **CLP controlando uma esteira de embalagem**: conta caixas com um sensor, para ao completar o lote, aciona um pistão para empurrar o lote e volta a rodar sozinha. Tem alarme de falta de produto e parada de emergência com rearme.

O código segue a mesma lógica de um programa em **ladder**: ciclo de varredura (lê entradas → executa as redes → atualiza saídas), selo de auto-retenção, temporizador **TON**, contador **CTU** e detecção de borda (**R_TRIG**), como na norma IEC 61131-3. Fiz para treinar a lógica do curso técnico em Automação Industrial sem precisar de um CLP físico.

## Mapa de entradas e saídas

| Endereço | Tag | Tipo | Função |
|---|---|---|---|
| I0.0 | start | Botão NA | Liga o modo automático |
| I0.1 | stop | Botão **NF** | Desliga (abre o circuito ao pressionar) |
| I0.2 | emergencia | Botoeira **NF** | Para tudo e fica retida |
| I0.3 | sensor | Sensor de presença | Detecta cada caixa |
| I0.4 | rearme | Botão NA | Libera emergência e alarme |
| Q0.0 | motor | Contator | Motor da esteira |
| Q0.1 | pistao | Válvula solenoide | Empurra o lote (2 s) |
| Q0.2 | lampada_lote | Sinaleiro | Lote completo |
| Q0.3 | alarme | Sirene | Emergência ou falta de produto |

Botões de parada e emergência são NF de propósito: se o fio romper, a máquina para (falha segura).

## Lógica em ladder

```
Rede 1 - Emergência retida
 |--[/ I0.2 ]---------------------------( S  M0.1 )--|
 |--[ I0.2 ]----[ I0.4 ]----------------( R  M0.1 )--|

Rede 2 - Falta de produto (15 s sem caixa com motor ligado)
 |--[ Q0.0 ]----[/ I0.3 ]----[ TON T1 15s ]-( S  M0.2 )--|
 |--[ I0.4 ]------------------------------( R  M0.2 )--|

Rede 3 - Modo automático com selo
 |--+--[ I0.0 ]--+--[/ M0.1 ]--[ I0.1 ]--[/ M0.2 ]--( M0.0 )--|
 |  +--[ M0.0 ]--+                                            |

Rede 4 - Contagem de caixas
 |--[ P I0.3 ]--[ Q0.0 ]--------------[ CTU C1  PV=10 ]--|
 |--[ T2 ]------------------------------------( R  C1 )--|

Rede 5 - Pistão do lote
 |--[ C1 ]----[/ M0.1 ]----[ TON T2 2s ]----------------|
 |--[ C1 ]----[/ M0.1 ]----[/ T2 ]------------( Q0.1 )--|

Rede 6 - Saídas
 |--[ M0.0 ]--[/ C1 ]-------------------------( Q0.0 )--|
 |--[ C1 ]------------------------------------( Q0.2 )--|
 |--+--[ M0.2 ]--+----------------------------( Q0.3 )--|
 |  +--[ M0.1 ]--+                                       |
```

## Como usar

Precisa só do Python 3.10 ou mais novo, sem bibliotecas extras.

```bash
python clp.py --caixas 25 --lote 10
```

```
   1.0 s  START pressionado
   1.0 s  Q0.0 motor: LIGA
  15.7 s  Q0.0 motor: desliga
  15.7 s  Q0.1 pistao: LIGA (caixas no lote: 10)
  15.7 s  Q0.2 lampada_lote: LIGA
  17.6 s  Q0.1 pistao: desliga
  17.7 s  Q0.0 motor: LIGA
  ...
  57.4 s  Q0.0 motor: desliga
  57.4 s  Q0.3 alarme: LIGA
------------------------------------------------
Lotes completos: 2
Caixas contadas: 25
Alarme ativo no fim: sim
```

Com 25 caixas e lote de 10, ele fecha 2 lotes, conta as 5 que sobram e, sem produto na linha, dispara o alarme 15 s depois.

Para ver a emergência: `python clp.py --caixas 30 --emergencia-em 12` (aciona aos 12 s, rearma aos 15 s e religa aos 16 s).

Opções: `--caixas`, `--lote`, `--intervalo` (segundos entre caixas), `--duracao` (tempo simulado) e `--emergencia-em`.

## Testes

```bash
python -m unittest -v
```

Os testes cobrem os blocos (TON, CTU, borda), o selo, o STOP NF, o ciclo do pistão, o alarme, a emergência retida e um caso real que pegou um bug: caixa parada em cima do sensor quando a esteira para não pode ser contada de novo quando ela religa.

## O que pratiquei

- Ciclo de varredura e imagem de entradas/saídas de um CLP
- Blocos da IEC 61131-3: selo, TON, CTU, R_TRIG, set/reset
- Segurança de máquina: contatos NF, emergência retida, rearme manual
- Python com `dataclasses`, `argparse` e testes com `unittest`
