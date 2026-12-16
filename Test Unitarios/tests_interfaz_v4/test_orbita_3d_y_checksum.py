import sys
import unittest
from unittest.mock import MagicMock, patch

sys.modules["serial"] = MagicMock()
with patch("tkinter.Tk") as mock_root:
    mock_root.return_value = MagicMock()
    import Interfaz_V4 as app


class TestOrbita3DYChecksum(unittest.TestCase):
    def setUp(self):
        app.limpiar_estado_telemetria_local()

    def test_checksum_tramas(self):
        trama_ok = f"7:6771000.0:0.0:0.0*{app.calcular_checksum('7:6771000.0:0.0:0.0')}"
        self.assertEqual(app.verificar_y_extraer(trama_ok), "7:6771000.0:0.0:0.0")
        self.assertIsNone(app.verificar_y_extraer("7:6771000.0:0.0:0.0*00"))

    def test_camara_3d_sigue_satelite(self):
        app.orbita_x.append(0.0)
        app.orbita_y.append(6771000.0)
        app.orbita_z.append(0.0)
        elev, azim = app.calcular_angulos_camara_satelite()
        self.assertAlmostEqual(azim, 90.0, places=3)
        self.assertAlmostEqual(elev, 20.0, places=3)

    def test_esfera_tierra_radio_correcto(self):
        X, Y, Z, _ = app.generar_esfera_tierra_3d(n_lon=30, n_lat=15)
        radios = (X**2 + Y**2 + Z**2) ** 0.5
        self.assertTrue((abs(radios - app.R_EARTH) < 1.0).all())


if __name__ == "__main__":
    unittest.main(verbosity=2)
