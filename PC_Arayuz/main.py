"""
main.py — Kızaklı Step Motor arayüzünü başlatır.

Çalıştırma:
    VS Code  : bu klasörü açın, F5'e basın
    Komut    : python main.py          (karta bağlanmak için)
               python main.py --sim    (kart yokken simülatörle)

Ekran yerleşimi (numaralar panel başlıklarında görünür):
    1 Genel kontrol (üst çubuk)   2 3B görünüm   3 Kalibrasyon   4 Sağlık puanı
    5 Sinyal ayarları             6 Bileşen ömrü 7 Grafikler     8 Analiz / eğitim / PDF

Dosyalar (arayuz/ klasörü):
    ana_pencere.py        panel 1 + yerleşim, kartla haberleşme, acil durdurma kilidi
    dijital_ikiz.py       panel 2 — 3B model
    panel_kalibrasyon.py  panel 3 — referans, ileri uç, sıfır noktası
    panel_saglik.py       panel 4 — anlık parametreler ve sağlık puanı, ölçütler
    panel_sinyal.py       panel 5 — sinyal türü ve parametreleri
    panel_omur.py         panel 6 — bileşen ömrü (kalıcı)
    panel_grafik.py       panel 7 — konum/hız ve hata grafikleri
    panel_analiz.py       panel 8 — sınırlar, sağlık testi, model eğitimi, PDF rapor
    saglik_modeli.py      sağlık algoritması (sınır + model tabanlı) ve dönem analizi
    veri_kaydi.py         telemetri işleme, kayıt, bileşen ömrü
    sinyal_kontrol.py     sinyal güvenlik kontrolü ve kart komutu
    rutinler.py           sağlık testi ve eğitim için otomatik sinyal dizileri
    pdf_rapor.py          PDF sağlık raporu
    sinyaller.py          sinyal formülleri (kart ile aynı)
    baglanti.py           seri port ve simülatör bağlantısı
    simulator.py          kart yokken sanal kızak (veriler gerçek değildir, ekranda belirtilir)
    ayarlar.py            mekanik ayarlar, sınırlar, ölçütler, mm ↔ step dönüşümü
"""
import sys

from PySide6 import QtGui, QtWidgets

from arayuz.ana_pencere import AnaPencere
from arayuz.baglanti import SIMULATOR


def koyu_tema(uygulama):
    uygulama.setStyle("Fusion")
    p = QtGui.QPalette()
    for rol, renk in ((QtGui.QPalette.Window, "#1b1f26"), (QtGui.QPalette.WindowText, "#e2e8f0"),
                      (QtGui.QPalette.Base, "#12151a"), (QtGui.QPalette.AlternateBase, "#1f242c"),
                      (QtGui.QPalette.Text, "#e2e8f0"), (QtGui.QPalette.Button, "#272d36"),
                      (QtGui.QPalette.ButtonText, "#e2e8f0"), (QtGui.QPalette.Highlight, "#2563eb"),
                      (QtGui.QPalette.HighlightedText, "#ffffff"), (QtGui.QPalette.ToolTipBase, "#272d36"),
                      (QtGui.QPalette.ToolTipText, "#e2e8f0")):
        p.setColor(rol, QtGui.QColor(renk))
    uygulama.setPalette(p)


def main():
    uygulama = QtWidgets.QApplication(sys.argv)
    koyu_tema(uygulama)
    pencere = AnaPencere()
    pencere.showMaximized()                   # tüm paneller ekrana sığsın
    if "--sim" in sys.argv:
        pencere.port_kutusu.setCurrentText(SIMULATOR)
        pencere.baglan_kes()
    sys.exit(uygulama.exec())


if __name__ == "__main__":
    main()
