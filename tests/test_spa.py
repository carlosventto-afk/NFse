from app.main import arquivo_do_frontend


def _dist(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "index.html").write_text("<html></html>")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path / "assets").mkdir()
    return tmp_path


def test_arquivo_da_raiz_do_build_e_servido_como_ele_mesmo(tmp_path):
    dist = _dist(tmp_path)
    assert arquivo_do_frontend(dist, "favicon.svg") == dist / "favicon.svg"


def test_rota_do_react_devolve_o_index(tmp_path):
    dist = _dist(tmp_path)
    assert arquivo_do_frontend(dist, "notas") == dist / "index.html"
    assert arquivo_do_frontend(dist, "") == dist / "index.html"
    assert arquivo_do_frontend(dist, "assets") == dist / "index.html"


def test_caminho_que_sai_do_build_devolve_o_index(tmp_path):
    dist = _dist(tmp_path / "dist")
    (tmp_path / "segredo.txt").write_text("x")
    assert arquivo_do_frontend(dist, "../segredo.txt") == dist / "index.html"
