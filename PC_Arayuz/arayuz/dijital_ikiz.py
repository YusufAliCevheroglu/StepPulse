"""
Kızaklı sistemin 3B dijital ikizi (pyqtgraph.opengl).

Parametrik model: taban, NEMA17 motor, arkasında E38 enkoder, vidalı mil, iki kılavuz mil,
araba (kızak), uç yatağı ve geri uçtaki limit anahtarı. Fareyle döndürülür / yakınlaştırılır.

  - Opak (turuncu) araba : enkoderden ölçülen GERÇEK konum
  - Yarı saydam (mavi)   : komut edilen konum (ayrışırsa adım kaçırma görünür)
  - Yeşil çizgi          : sıfır noktası
  - Sarı ok              : hareket yönü (boyu hızla artar)
"""
import numpy as np
import pyqtgraph.opengl as gl
from pyqtgraph.Qt import QtGui


def box_mesh(sx, sy, sz):
    x, y, z = sx / 2, sy / 2, sz / 2
    v = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z],
                  [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]], dtype=float)
    f = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                  [2, 3, 7], [2, 7, 6], [1, 2, 6], [1, 6, 5], [0, 4, 7], [0, 7, 3]])
    return gl.MeshData(vertexes=v, faces=f)


def cyl_x(radius, length, cols=24):
    """x ekseni boyunca uzanan silindir (başlangıç x=0)."""
    md = gl.MeshData.cylinder(rows=2, cols=cols, radius=[radius, radius], length=length)
    v = md.vertexes()
    v = v[:, [2, 1, 0]]          # z -> x
    return gl.MeshData(vertexes=v, faces=md.faces())


class Twin3D(gl.GLViewWidget):
    def __init__(self, travel_mm=200.0, parent=None):
        super().__init__(parent)
        self.setBackgroundColor((24, 27, 33))
        self.travel = travel_mm
        self.items = []
        self.carriage = self.ghost = None
        self.sw_min = self.sw_max = None
        self.screw_mark = None
        self.build()
        self.setCameraPosition(distance=travel_mm * 2.2 + 200, elevation=24, azimuth=-62)

    def _add(self, md, color, x=0, y=0, z=0, translucent=False):
        it = gl.GLMeshItem(meshdata=md, color=color, smooth=False, shader="shaded",
                           glOptions="translucent" if translucent else "opaque")
        it.translate(x, y, z)
        self.addItem(it)
        self.items.append(it)
        return it

    def build(self):
        for it in self.items:
            self.removeItem(it)
        self.items.clear()
        L = self.travel
        cw = 50.0                                   # araba genişliği (x)
        x_end = L + cw                              # kızak boyu
        cx = (x_end - 70) / 2
        self.center_x = cx
        grid = gl.GLGridItem()
        grid.setSize(x_end + 300, 300)
        grid.setSpacing(20, 20)
        grid.translate(cx, 0, -1)
        self.addItem(grid)
        self.items.append(grid)

        alu, dark, steel = (0.70, 0.72, 0.76, 1), (0.16, 0.17, 0.19, 1), (0.85, 0.86, 0.88, 1)
        # taban
        self._add(box_mesh(x_end + 120, 90, 8), alu, cx, 0, 4)
        # motor (NEMA17 42x42x48) ve enkoder (Ø38)
        self._add(box_mesh(48, 42, 42), dark, -54, 0, 40)
        self._add(box_mesh(6, 42, 42), alu, -27, 0, 40)
        self._add(cyl_x(19, 30), (0.10, 0.25, 0.55, 1), -108, 0, 40)
        self._add(cyl_x(3, 30), steel, -80, 0, 40)
        # motor tarafı ve uç yatakları
        self._add(box_mesh(14, 90, 60), alu, -17, 0, 34)
        self._add(box_mesh(14, 90, 60), alu, x_end + 7, 0, 34)
        # vidalı mil ve kılavuz miller
        self._add(cyl_x(4, x_end + 10), (0.75, 0.62, 0.30, 1), -10, 0, 40)
        self._add(cyl_x(4, x_end + 10), steel, -10, 28, 40)
        self._add(cyl_x(4, x_end + 10), steel, -10, -28, 40)
        # geri uçtaki limit anahtarı (D7)
        self.sw_min = self._add(box_mesh(10, 14, 14), (0.2, 0.7, 0.3, 1), 3, 38, 18)
        # araba: gerçek (opak) + komut (hayalet)
        self.cw = cw
        self.carriage = self._add(box_mesh(cw, 80, 30), (0.95, 0.55, 0.10, 1), 0, 0, 52)
        self.ghost = self._add(box_mesh(cw, 82, 32), (0.3, 0.7, 1.0, 0.28), 0, 0, 52, translucent=True)
        # mil üzerinde dönen işaret (dönüş görselleştirmesi)
        self.screw_mark = self._add(box_mesh(2, 2, 12), (0.9, 0.1, 0.1, 1), -5, 0, 40)
        # sıfır noktası işareti ve hareket yönü oku
        self.sifir_cizgi = gl.GLLinePlotItem(pos=np.zeros((2, 3)), color=(0.3, 0.9, 0.4, 1), width=3)
        self.ok = gl.GLLinePlotItem(pos=np.zeros((2, 3)), color=(1.0, 0.85, 0.2, 1), width=4, mode="lines")
        for it in (self.sifir_cizgi, self.ok):
            self.addItem(it)
            self.items.append(it)
        self.durum_guncelle(0, 0, 0, False, 0.0, 0.0)

    def set_travel(self, mm):
        if mm > 10 and abs(mm - self.travel) > 1:
            self.travel = mm
            self.build()

    def durum_guncelle(self, gercek_mm, komut_mm, aci, anahtar, hiz, sifir_mm):
        """Konumlar makine koordinatında (0 = HOME). hiz: mm/s (ok yönü ve uzunluğu)."""
        x0 = self.cw / 2 + 2
        sinirla = lambda v: max(0.0, min(self.travel, v))
        x = x0 + sinirla(gercek_mm)
        self.carriage.resetTransform()
        self.carriage.translate(x, 0, 52)
        self.ghost.resetTransform()
        self.ghost.translate(x0 + sinirla(komut_mm), 0, 52)
        self.screw_mark.resetTransform()
        self.screw_mark.rotate(aci, 1, 0, 0)
        self.screw_mark.translate(-5, 0, 40)
        self.sw_min.setColor((0.95, 0.15, 0.15, 1) if anahtar else (0.2, 0.7, 0.3, 1))
        xs = x0 + sinirla(sifir_mm)
        self.sifir_cizgi.setData(pos=np.array([[xs, -50, 8], [xs, 50, 8]]))
        if abs(hiz) > 0.5:                                          # hareket varsa ok göster
            yon = 1 if hiz > 0 else -1
            boy = min(25 + abs(hiz), 90)
            uc = x + yon * boy
            self.ok.setData(pos=np.array([[x, 0, 80], [uc, 0, 80], [uc, 0, 80], [uc - yon * 12, 8, 80],
                                          [uc, 0, 80], [uc - yon * 12, -8, 80]]))
        else:
            self.ok.setData(pos=np.zeros((2, 3)))
