import unittest

from clp import CTU, TON, BordaSubida, Entradas, Planta, ProgramaEsteira, main, simular

DT = 100


def rodar(programa: ProgramaEsteira, entradas: Entradas, ms: int):
    saidas = None
    for _ in range(ms // DT):
        saidas = programa.varrer(entradas, DT)
    return saidas


class TestBlocos(unittest.TestCase):
    def test_borda_de_subida_gera_um_pulso(self):
        borda = BordaSubida()
        self.assertEqual([borda(s) for s in [False, True, True, False, True]], [False, True, False, False, True])

    def test_ton_so_liga_depois_do_preset_e_zera_ao_soltar(self):
        t = TON(300)
        self.assertFalse(t.atualizar(True, DT))
        self.assertFalse(t.atualizar(True, DT))
        self.assertTrue(t.atualizar(True, DT))
        self.assertFalse(t.atualizar(False, DT))
        self.assertEqual(t.decorrido_ms, 0)

    def test_ctu_conta_bordas_e_reseta(self):
        c = CTU(2)
        for sinal in [True, True, False, True]:
            c.atualizar(sinal)
        self.assertEqual(c.valor, 2)
        self.assertTrue(c.saida)
        c.atualizar(False, resetar=True)
        self.assertEqual(c.valor, 0)
        self.assertFalse(c.saida)


class TestPrograma(unittest.TestCase):
    def test_start_liga_e_selo_mantem(self):
        p = ProgramaEsteira()
        self.assertTrue(p.varrer(Entradas(start=True), DT).motor)
        self.assertTrue(rodar(p, Entradas(sensor=False), 1000).motor)

    def test_stop_nf_desliga(self):
        p = ProgramaEsteira()
        p.varrer(Entradas(start=True), DT)
        self.assertFalse(p.varrer(Entradas(stop=False), DT).motor)
        self.assertFalse(p.varrer(Entradas(), DT).motor)

    def test_lote_completo_para_esteira_e_aciona_pistao_por_2s(self):
        p = ProgramaEsteira(tamanho_lote=2)
        p.varrer(Entradas(start=True), DT)
        for _ in range(2):
            p.varrer(Entradas(sensor=True), DT)
            p.varrer(Entradas(sensor=False), DT)
        saidas = p.saidas
        self.assertFalse(saidas.motor)
        self.assertTrue(saidas.pistao)
        self.assertTrue(saidas.lampada_lote)
        rodar(p, Entradas(), 2000)
        saidas = p.varrer(Entradas(), DT)
        self.assertFalse(saidas.pistao)
        self.assertTrue(saidas.motor)
        self.assertEqual(p.contador.valor, 0)
        self.assertEqual(p.lotes, 1)

    def test_caixa_parada_no_sensor_nao_conta_duas_vezes(self):
        p = ProgramaEsteira(tamanho_lote=1)
        p.varrer(Entradas(start=True), DT)
        rodar(p, Entradas(sensor=True), 3000)  # lote completa, pistão e religa com a caixa no sensor
        self.assertEqual(p.caixas_contadas, 1)

    def test_falta_de_produto_dispara_alarme_e_exige_rearme(self):
        p = ProgramaEsteira()
        p.varrer(Entradas(start=True), DT)
        saidas = rodar(p, Entradas(), 15100)
        self.assertTrue(saidas.alarme)
        self.assertFalse(saidas.motor)
        self.assertFalse(p.varrer(Entradas(start=True), DT).motor)
        p.varrer(Entradas(rearme=True), DT)
        self.assertTrue(p.varrer(Entradas(start=True), DT).motor)

    def test_emergencia_fica_retida_ate_rearme(self):
        p = ProgramaEsteira()
        p.varrer(Entradas(start=True), DT)
        self.assertFalse(p.varrer(Entradas(emergencia=False), DT).motor)
        saidas = p.varrer(Entradas(start=True), DT)  # botoeira liberada, sem rearme
        self.assertFalse(saidas.motor)
        self.assertTrue(saidas.alarme)
        p.varrer(Entradas(rearme=True), DT)
        self.assertTrue(p.varrer(Entradas(start=True), DT).motor)

    def test_lote_invalido(self):
        with self.assertRaises(ValueError):
            ProgramaEsteira(0)


class TestSimulacao(unittest.TestCase):
    def test_planta_para_sem_motor(self):
        planta = Planta(caixas=1, intervalo_s=1.0)
        self.assertFalse(any(planta.sensor(False, DT) for _ in range(50)))

    def test_cenario_padrao(self):
        r = simular(caixas=25, lote=10)
        self.assertEqual(r.lotes, 2)
        self.assertEqual(r.caixas_contadas, 25)
        self.assertTrue(r.alarme_final)

    def test_cenario_com_emergencia(self):
        r = simular(caixas=30, lote=10, emergencia_em=12)
        self.assertEqual(r.caixas_contadas, 30)
        self.assertTrue(any("EMERGÊNCIA" in e for e in r.eventos))

    def test_linha_de_comando(self):
        self.assertEqual(main(["--caixas", "5", "--lote", "5", "--duracao", "20"]), 0)


if __name__ == "__main__":
    unittest.main()
