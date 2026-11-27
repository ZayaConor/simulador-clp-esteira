"""Simulador de CLP: esteira de embalagem com contagem de caixas.

Reproduz em Python o ciclo de varredura de um CLP (ler entradas -> executar o
programa -> atualizar saídas) e os blocos mais usados em ladder: selo
(auto-retenção), temporizador TON, contador CTU e detecção de borda.

O programa controla uma esteira que conta caixas com um sensor. Ao completar
o lote, a esteira para, um pistão empurra o lote por 2 s e a contagem
recomeça. Se a esteira rodar 15 s sem passar caixa, dispara o alarme de falta
de produto. A emergência para tudo e só libera depois do rearme.

Uso:
    python clp.py --caixas 25 --lote 10
    python clp.py --caixas 30 --emergencia-em 12
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field, fields

TEMPO_PISTAO_MS = 2000
TEMPO_FALTA_PRODUTO_MS = 15000


# --------------------------------------------------------------------------
# Blocos de função (equivalentes aos da IEC 61131-3)
# --------------------------------------------------------------------------


class BordaSubida:
    """R_TRIG: gera um pulso de um ciclo quando o sinal vai de 0 para 1."""

    def __init__(self) -> None:
        self._anterior = False

    def __call__(self, sinal: bool) -> bool:
        pulso = sinal and not self._anterior
        self._anterior = sinal
        return pulso


@dataclass
class TON:
    """Temporizador com retardo na energização."""

    preset_ms: int
    decorrido_ms: int = 0
    saida: bool = False

    def atualizar(self, entrada: bool, dt_ms: int) -> bool:
        if entrada:
            self.decorrido_ms = min(self.decorrido_ms + dt_ms, self.preset_ms)
        else:
            self.decorrido_ms = 0
        self.saida = entrada and self.decorrido_ms >= self.preset_ms
        return self.saida


@dataclass
class CTU:
    """Contador crescente: soma 1 a cada borda de subida da entrada."""

    preset: int
    valor: int = 0
    saida: bool = False
    _borda: BordaSubida = field(default_factory=BordaSubida, repr=False)

    def atualizar(self, contar: bool, resetar: bool = False) -> bool:
        pulso = self._borda(contar)
        if resetar:
            self.valor = 0
        elif pulso:
            self.valor += 1
        self.saida = self.valor >= self.preset
        return self.saida


# --------------------------------------------------------------------------
# Imagem de entradas e saídas
# --------------------------------------------------------------------------


@dataclass
class Entradas:
    start: bool = False  # I0.0 botão NA
    stop: bool = True  # I0.1 botão NF (True = não pressionado)
    emergencia: bool = True  # I0.2 botoeira NF (True = liberada)
    sensor: bool = False  # I0.3 sensor de presença de caixa
    rearme: bool = False  # I0.4 botão NA


@dataclass
class Saidas:
    motor: bool = False  # Q0.0 contator do motor da esteira
    pistao: bool = False  # Q0.1 válvula do pistão
    lampada_lote: bool = False  # Q0.2 sinaleiro "lote completo"
    alarme: bool = False  # Q0.3 sirene / sinaleiro de falha


ENDERECOS = {
    "start": "I0.0",
    "stop": "I0.1",
    "emergencia": "I0.2",
    "sensor": "I0.3",
    "rearme": "I0.4",
    "motor": "Q0.0",
    "pistao": "Q0.1",
    "lampada_lote": "Q0.2",
    "alarme": "Q0.3",
}


# --------------------------------------------------------------------------
# Programa do CLP
# --------------------------------------------------------------------------


class ProgramaEsteira:
    """Lógica ladder da esteira, executada uma vez por ciclo de varredura."""

    def __init__(self, tamanho_lote: int = 10) -> None:
        if tamanho_lote < 1:
            raise ValueError("o lote precisa ter pelo menos 1 caixa")
        self.auto = False  # M0.0 modo automático (selo)
        self.emergencia_ativa = False  # M0.1 emergência retida
        self.falta_produto = False  # M0.2 alarme retido
        self.contador = CTU(tamanho_lote)
        self.t_pistao = TON(TEMPO_PISTAO_MS)
        self.t_falta = TON(TEMPO_FALTA_PRODUTO_MS)
        self.saidas = Saidas()
        self.lotes = 0
        self.caixas_contadas = 0
        self._borda_lote = BordaSubida()
        self._borda_sensor = BordaSubida()

    def varrer(self, e: Entradas, dt_ms: int) -> Saidas:
        anterior = self.saidas

        # Rede 1: emergência fica retida até o rearme com a botoeira liberada.
        if not e.emergencia:
            self.emergencia_ativa = True
        elif e.rearme:
            self.emergencia_ativa = False
        seguro = not self.emergencia_ativa

        # Rede 2: esteira ligada sem ver caixa por 15 s = falta de produto.
        if self.t_falta.atualizar(anterior.motor and not e.sensor, dt_ms):
            self.falta_produto = True
        if e.rearme:
            self.falta_produto = False

        # Rede 3: modo automático com selo. STOP é NF, por isso entra direto.
        self.auto = seguro and e.stop and not self.falta_produto and (e.start or self.auto)

        # Rede 4: conta a borda do sensor só com a esteira andando; zera ao fim
        # do pistão. A borda é tirada do sensor sozinho: se a esteira parar com
        # uma caixa em cima do sensor, ela não é contada de novo ao religar.
        nova_caixa = self._borda_sensor(e.sensor) and anterior.motor
        valor_antes = self.contador.valor
        lote = self.contador.atualizar(nova_caixa, resetar=self.t_pistao.saida)
        if self.contador.valor > valor_antes:
            self.caixas_contadas += 1
        if self._borda_lote(lote):
            self.lotes += 1

        # Rede 5: pistão empurra o lote durante TEMPO_PISTAO_MS.
        self.t_pistao.atualizar(lote and seguro, dt_ms)

        self.saidas = Saidas(
            motor=self.auto and not lote,
            pistao=lote and seguro and not self.t_pistao.saida,
            lampada_lote=lote,
            alarme=self.falta_produto or self.emergencia_ativa,
        )
        return self.saidas


# --------------------------------------------------------------------------
# Simulação da planta (a esteira física)
# --------------------------------------------------------------------------


class Planta:
    """Gera o sinal do sensor: uma caixa passa a cada `intervalo_s` de esteira andando."""

    def __init__(self, caixas: int, intervalo_s: float = 1.5, largura_s: float = 0.3) -> None:
        if caixas < 0 or intervalo_s <= largura_s or largura_s <= 0:
            raise ValueError("parâmetros da planta inválidos")
        self.restantes = caixas
        self.intervalo_ms = int(intervalo_s * 1000)
        self.largura_ms = int(largura_s * 1000)
        self._posicao_ms = 0

    def sensor(self, motor_ligado: bool, dt_ms: int) -> bool:
        if motor_ligado and self.restantes > 0:
            self._posicao_ms += dt_ms
            if self._posicao_ms >= self.intervalo_ms:
                self._posicao_ms -= self.intervalo_ms
                self.restantes -= 1
        if self.restantes <= 0:
            return False
        return self._posicao_ms >= self.intervalo_ms - self.largura_ms


@dataclass
class Acao:
    """Operador mantém uma entrada num valor entre inicio_ms e fim_ms."""

    inicio_ms: int
    fim_ms: int
    entrada: str
    valor: bool
    descricao: str


@dataclass
class Resultado:
    eventos: list[str]
    lotes: int
    caixas_contadas: int
    alarme_final: bool


def roteiro_padrao(emergencia_em: float | None) -> list[Acao]:
    acoes = [Acao(1000, 1200, "start", True, "START pressionado")]
    if emergencia_em is not None:
        t = int(emergencia_em * 1000)
        acoes += [
            Acao(t, t + 500, "emergencia", False, "EMERGÊNCIA acionada"),
            Acao(t + 3000, t + 3200, "rearme", True, "REARME pressionado"),
            Acao(t + 4000, t + 4200, "start", True, "START pressionado"),
        ]
    return acoes


def simular(
    caixas: int = 25,
    lote: int = 10,
    intervalo_s: float = 1.5,
    duracao_s: float = 70,
    emergencia_em: float | None = None,
    dt_ms: int = 100,
) -> Resultado:
    programa = ProgramaEsteira(lote)
    planta = Planta(caixas, intervalo_s)
    roteiro = roteiro_padrao(emergencia_em)
    eventos: list[str] = []
    anterior = Saidas()

    for passo in range(int(duracao_s * 1000 / dt_ms) + 1):
        t = passo * dt_ms
        entradas = Entradas()
        for acao in roteiro:
            if acao.inicio_ms <= t < acao.fim_ms:
                setattr(entradas, acao.entrada, acao.valor)
                if t == acao.inicio_ms:
                    eventos.append(f"{t / 1000:6.1f} s  {acao.descricao}")
        entradas.sensor = planta.sensor(programa.saidas.motor, dt_ms)

        saidas = programa.varrer(entradas, dt_ms)
        for campo in fields(Saidas):
            nome = campo.name
            if getattr(saidas, nome) != getattr(anterior, nome):
                estado = "LIGA" if getattr(saidas, nome) else "desliga"
                detalhe = f" (caixas no lote: {programa.contador.valor})" if nome == "pistao" and saidas.pistao else ""
                eventos.append(f"{t / 1000:6.1f} s  {ENDERECOS[nome]} {nome}: {estado}{detalhe}")
        anterior = saidas

    return Resultado(eventos, programa.lotes, programa.caixas_contadas, programa.saidas.alarme)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Simulador de CLP para esteira de embalagem.")
    parser.add_argument("--caixas", type=int, default=25, help="caixas disponíveis na linha")
    parser.add_argument("--lote", type=int, default=10, help="caixas por lote")
    parser.add_argument("--intervalo", type=float, default=1.5, help="segundos entre caixas")
    parser.add_argument("--duracao", type=float, default=70, help="tempo simulado em segundos")
    parser.add_argument("--emergencia-em", type=float, default=None, help="aciona a emergência nesse instante (s)")
    args = parser.parse_args(argv)

    try:
        resultado = simular(args.caixas, args.lote, args.intervalo, args.duracao, args.emergencia_em)
    except ValueError as erro:
        parser.error(str(erro))

    print("\n".join(resultado.eventos))
    print("-" * 48)
    print(f"Lotes completos: {resultado.lotes}")
    print(f"Caixas contadas: {resultado.caixas_contadas}")
    print(f"Alarme ativo no fim: {'sim' if resultado.alarme_final else 'não'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
