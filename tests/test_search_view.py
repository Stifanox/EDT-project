"""Testy dymne wyszukiwania z filtrem i nawigacją między stronami."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from edt.models import EntityType
from edt.search.semantic import SemanticSearchError
from edt.services import build_services
from edt.ui import nav

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def search_app(monkeypatch):
    services = build_services(load_samples=False)
    old = services.ingest_file("starszy.txt", "Samochodów było wiele w 1997 roku.".encode())
    new = services.ingest_file("nowszy.txt", "Samochodów było wiele w 2023 roku.".encode())
    plain = services.ingest_file("bez_daty.txt", "Samochodów było wiele w mieście.".encode())
    assert old.ok and new.ok and plain.ok
    monkeypatch.setattr("edt.ui.state.get_services", lambda: services)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=45).run()
    app.switch_page(nav.PAGE_SEARCH).run()
    assert not app.exception
    return app, services, old.document.id


def test_search_filter_comparison_and_document_roundtrip(search_app):
    app, _, old_id = search_app
    app.text_input(key="_edt_search_query").input("samochodem").run()
    assert not app.exception
    assert {subheader.value for subheader in app.subheader} >= {
        "Słowa kluczowe", "TF-IDF", "Semantyczne", "Zgodność rankingów",
    }
    assert len(app.dataframe) == 3
    assert app.get("plotly_chart")
    assert any(">Samochodów</mark>" in item.value for item in app.markdown)

    app.multiselect(key="_edt_search_methods").set_value(["keyword"])
    app.slider(key="_edt_search_top_k").set_value(3)
    app.selectbox(key="_edt_search_entity_label").select(EntityType.DATE).run()
    assert not app.exception
    assert len(app.button) == 2  # dokument bez daty nie pasuje

    app.text_input(key="_edt_search_entity_query").input("199").run()
    app.selectbox(key="_edt_search_entity").select(("1997", EntityType.DATE)).run()
    assert not app.exception
    assert [button.label for button in app.button] == ["Otwórz"]
    app.button(key=f"search-open-keyword-{old_id}").click().run()
    assert not app.exception
    assert app.session_state["selected_doc_id"] == old_id
    assert app.session_state["highlight_terms"] == ["samochodów"]

    app.switch_page(nav.PAGE_DOCUMENT).run()
    assert not app.exception
    app.switch_page(nav.PAGE_SEARCH).run()
    assert not app.exception
    assert app.text_input(key="_edt_search_query").value == "samochodem"
    assert app.multiselect(key="_edt_search_methods").value == ["keyword"]
    assert app.slider(key="_edt_search_top_k").value == 3
    assert app.selectbox(key="_edt_search_entity_label").value == EntityType.DATE
    assert app.text_input(key="_edt_search_entity_query").value == "199"
    assert app.selectbox(key="_edt_search_entity").value == ("1997", EntityType.DATE)


def test_incoming_filter_and_semantic_failure_do_not_hide_other_methods(search_app, monkeypatch):
    app, services, old_id = search_app

    def unavailable(*args, **kwargs):
        raise SemanticSearchError("Model semantyczny jest niedostępny.")

    monkeypatch.setattr(services.engines["semantic"], "search", unavailable)
    app.session_state["edt_search_incoming_entity"] = ("1997", EntityType.DATE)
    app.text_input(key="_edt_search_query").input("samochody").run()
    assert not app.exception
    assert [warning.value for warning in app.warning] == ["Model semantyczny jest niedostępny."]
    assert app.selectbox(key="_edt_search_entity").value == ("1997", EntityType.DATE)
    assert {button.key for button in app.button} == {
        f"search-open-keyword-{old_id}", f"search-open-tfidf-{old_id}",
    }
