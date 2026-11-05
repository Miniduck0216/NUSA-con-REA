"""Estante: iconos por tipo, miniaturas, todos los archivos en una tira desplazable, Vaciar."""

from conftest import settle
from test_ui import click, hit_ids, open_page

from notch.data import describe_path, human_size


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(1536) == "1,5 KB"
    assert human_size(2_516_582) == "2,4 MB"
    assert human_size(52 * 1024 * 1024) == "52 MB"


def test_describe_path(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"x" * 2048)
    assert describe_path(f) == "2 KB"
    d = tmp_path / "carpeta"
    d.mkdir()
    (d / "1").write_text("1")
    assert describe_path(d) == "Carpeta · 1 elemento"
    assert describe_path(tmp_path / "no-existe") == "No encontrado"


def make_files(tmp_path, n):
    out = []
    for i in range(n):
        f = tmp_path / f"archivo-{i}.txt"
        f.write_text("x")
        out.append(f)
    return out


def test_all_files_reachable_by_scrolling(win, tmp_path):
    files = make_files(tmp_path, 9)
    win.shelf.add(files)
    win._shelf_changed()
    open_page(win, "shelf")
    first = {i for i in hit_ids(win) if i.startswith("s-file-")}
    assert "s-file-0" in first and "s-file-8" not in first  # no caben todos a la vez
    assert not any(t.startswith("+") for t in hit_ids(win))
    win._scroll_shelf(1e9)  # rueda hasta el final
    settle(win)
    last = {i for i in hit_ids(win) if i.startswith("s-file-")}
    assert "s-file-8" in last  # el último se puede ver y pulsar


def test_wheel_over_strip_scrolls_instead_of_changing_page(win, tmp_path):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    win.shelf.add(make_files(tmp_path, 9))
    open_page(win, "shelf")
    pos = win._hit_rect("s-file-0").center()
    ev = QWheelEvent(pos, win.mapToGlobal(pos), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                     Qt.NoScrollPhase, False)
    win.wheelEvent(ev)
    assert win.page_key() == "shelf" and win.shelf_scroll.target > 0


def test_drop_slides_to_new_files(win, tmp_path):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    win.shelf.add(make_files(tmp_path, 8))
    new = tmp_path / "nuevo.pdf"
    new.write_text("x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(new))])
    win.dropEvent(QDropEvent(QPointF(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert win.shelf_scroll.target == win._shelf_limits()[0] > 0


def test_image_gets_real_thumbnail_other_files_get_type_icon(win, tmp_path):
    from PySide6.QtGui import QColor, QImage

    img = QImage(400, 300, QImage.Format_RGB32)
    img.fill(QColor("#3fa7ff"))
    photo = tmp_path / "playa.png"
    img.save(str(photo))
    doc = tmp_path / "guia.docx"
    doc.write_bytes(b"PK")
    assert win.is_thumbnail(photo) and not win.is_thumbnail(doc)
    pix = win.file_pixmap(photo, 120)
    assert pix is not None and not pix.isNull() and pix.toImage().pixelColor(5, 5) == QColor("#3fa7ff")
    assert win.file_pixmap(photo, 120) is pix  # en caché
    win.file_pixmap(doc, 120)  # icono de Windows (o ninguno en offscreen): no debe fallar
    win.shelf.add([photo, doc])
    open_page(win, "shelf")
    win.grab()


def test_clear_button_in_header(win, tmp_path):
    win.shelf.add(make_files(tmp_path, 3))
    open_page(win, "shelf")
    click(win, "s-clear")
    assert win.shelf.paths == []
    assert "s-clear" not in hit_ids(win)  # sin archivos no hay nada que vaciar


def test_clipboard_strip_shows_all_items(win):
    from PySide6.QtWidgets import QApplication

    win._set_setting("clipboard_on", True)
    for i in range(8):
        win.clips.push(f"texto copiado número {i}")
    open_page(win, "shelf")
    click(win, "sv-clip")
    assert "s-clip-7" not in hit_ids(win)
    win._scroll_shelf(1e9)
    settle(win)
    assert "s-clip-7" in hit_ids(win)
    click(win, "s-clear")
    assert win.clips.items == []
    QApplication.clipboard()
