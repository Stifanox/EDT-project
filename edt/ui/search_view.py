"""Prezentacja wyników, porównania i filtrów encji w wyszukiwarce."""

from __future__ import annotations

import html
from itertools import combinations
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from edt.config import DEFAULT_TOP_K
from edt.interfaces import EntityIndex
from edt.models import EntityStat, EntityType, SearchResult
from edt.search.compare import comparison_table, pairwise_metrics, rank_shifts
from edt.search.semantic import SemanticSearchError
from edt.services import AppServices
from edt.ui import nav
from edt.ui.components import QUERY_HIGHLIGHT_STYLE, highlight_html

_STATE = "edt_search_options"
_INCOMING_ENTITY = "edt_search_incoming_entity"
_MARKDOWN = str.maketrans({char: "\\" + char for char in "\\`*[]"})
_EntityChoice = tuple[str, EntityType]


def open_search_for_entity(key: str, label: EntityType | str) -> None:
    """Otwórz wyszukiwarkę z encją wybraną na stronie NER."""
    st.session_state[_INCOMING_ENTITY] = (key, EntityType(label))
    st.switch_page(nav.PAGE_SEARCH)


def _widget_key(state: dict[str, Any], name: str) -> str:
    key = f"_edt_search_{name}"
    if key not in st.session_state:
        st.session_state[key] = state[name]
    return key


def _entity_filter(
    index: EntityIndex, state: dict[str, Any]
) -> tuple[EntityType | None, str, _EntityChoice | None]:
    with st.expander("Filtr encji", expanded=bool(state["entity_label"] or state["entity"])):
        type_col, query_col, entity_col = st.columns([1, 1, 2])
        label = type_col.selectbox(
            "Typ encji", [None, *EntityType], key=_widget_key(state, "entity_label"),
            format_func=lambda value: value.label_pl if value else "Wszystkie typy",
        )
        entity_query = query_col.text_input(
            "Znajdź encję", key=_widget_key(state, "entity_query"),
            placeholder="Wpisz fragment nazwy",
        )
        query = entity_query.strip()
        stats = index.entity_stats(query=query, label=label, limit=30)
        options = {(entity.key, entity.label): entity for entity in stats}
        entity_key = _widget_key(state, "entity")
        selected = st.session_state[entity_key]
        if selected is not None and label not in (None, selected[1]):
            selected = None
        if selected is not None and selected not in options:
            retained = next(
                (entity for entity in index.entity_stats(query=selected[0], label=selected[1])
                 if entity.key == selected[0]),
                None,
            )
            if retained is not None:
                options[selected] = retained
            else:
                selected = None
        if selected != st.session_state[entity_key]:
            st.session_state[entity_key] = selected
        entity = entity_col.selectbox(
            "Encja", [None, *options], key=entity_key,
            format_func=lambda value: _entity_label(options[value]) if value else "Dowolna encja",
        )
        if query and not stats:
            st.caption("Brak encji pasujących do wpisanej nazwy.")
    return label, entity_query, entity


def _entity_label(entity: EntityStat) -> str:
    return f"{entity.text} · {entity.label.label_pl} ({entity.doc_count})"


def _render_results(items: list[SearchResult], method: str) -> None:
    if not items:
        st.caption("Brak wyników.")
    for hit in items:
        with st.container(border=True):
            name = html.escape(hit.doc_name).translate(_MARKDOWN)
            st.markdown(f"**{hit.rank}. {name}** · `{hit.score:.3f}`")
            style = QUERY_HIGHLIGHT_STYLE + ";color:#24211a"
            st.markdown(highlight_html(
                hit.snippet, ((start, end, style) for start, end in hit.snippet_highlights)
            ), unsafe_allow_html=True)
            if st.button("Otwórz", key=f"search-open-{method}-{hit.doc_id}"):
                terms = hit.details.get("highlight_terms")
                if terms is None:
                    terms = list(dict.fromkeys(hit.snippet[start:end]
                                               for start, end in hit.snippet_highlights))
                nav.open_document(hit.doc_id, highlight_terms=terms)


def _render_comparison(
    rankings: dict[str, list[SearchResult]], labels: dict[str, str], top_k: int
) -> None:
    if len(rankings) < 2:
        st.info("Wybierz co najmniej dwie dostępne metody, żeby porównać rankingi.")
        return
    if not any(rankings.values()):
        st.info("Brak wyników do porównania.")
        return

    normalize = st.checkbox("Pokaż wynik względny w skali 0–1")
    score_label = "Wynik względny" if normalize else "Wynik"
    columns = {f"{method}_{suffix}": f"{label} · {title}"
               for method, label in labels.items()
               for suffix, title in (("rank", "Pozycja"), ("score", score_label))}
    table = comparison_table(rankings, normalize=normalize).drop(columns="doc_id")
    st.dataframe(
        table.rename(columns={"doc_name": "Dokument", **columns}), hide_index=True,
        width="stretch",
        column_config={name: st.column_config.NumberColumn(format="%.3f")
                       for column, name in columns.items() if column.endswith("_score")},
    )
    metrics = pairwise_metrics(rankings, top_k)
    metrics["base"] = metrics["base"].map(labels)
    metrics["other"] = metrics["other"].map(labels)
    st.subheader("Zgodność rankingów")
    st.dataframe(
        metrics.rename(columns={
            "base": "Metoda bazowa", "other": "Druga metoda", "common": "Wspólne dokumenty",
            "overlap_at_k": f"Overlap@{top_k}", "jaccard_at_k": f"Jaccard@{top_k}",
            "kendall_tau": "Kendall τ-b",
        }), hide_index=True, width="stretch",
    )
    st.caption("Kendall τ-b wymaga co najmniej dwóch wspólnych dokumentów.")
    base, other = st.selectbox(
        "Metody do porównania pozycji", list(combinations(rankings, 2)),
        format_func=lambda pair: f"{labels[pair[0]]} → {labels[pair[1]]}",
    )
    shifts = rank_shifts(rankings, base, other)
    shared = shifts.dropna(subset=["delta_rank"])
    if not shared.empty:
        figure = go.Figure()
        for row in shared.itertuples():
            figure.add_trace(go.Scatter(
                x=[labels[base], labels[other]], y=[row.base_rank, row.other_rank],
                mode="lines+markers", name=row.doc_name, text=[row.doc_name] * 2,
                hovertemplate="%{text}<br>Pozycja %{y}<extra></extra>", showlegend=False,
            ))
        figure.update_layout(
            yaxis={"title": "Pozycja w rankingu", "autorange": "reversed", "dtick": 1},
            margin={"l": 8, "r": 8, "t": 12, "b": 8}, height=300,
        )
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    st.dataframe(
        shifts.drop(columns="doc_id").rename(columns={
            "doc_name": "Dokument", "base_rank": labels[base], "other_rank": labels[other],
            "delta_rank": "Δ pozycji",
        }), hide_index=True, width="stretch",
    )


def render_search_page(services: AppServices) -> None:
    """Wyświetl ustawienia, wyszukaj przez fasadę i pokaż porównanie dostępnych metod."""
    st.title("Wyszukiwarka")
    labels = {name: engine.label for name, engine in services.engines.items()}
    state = st.session_state.setdefault(_STATE, {
        "query": "", "top_k": DEFAULT_TOP_K, "methods": list(labels),
        "entity_label": None, "entity_query": "", "entity": None,
    })
    if incoming := st.session_state.pop(_INCOMING_ENTITY, None):
        state.update(entity_label=incoming[1], entity_query="", entity=incoming)
        for name in ("entity_label", "entity_query", "entity"):
            st.session_state.pop(f"_edt_search_{name}", None)

    query = st.text_input(
        "Zapytanie", key=_widget_key(state, "query"), placeholder="np. samochody elektryczne",
        help='Słowa kluczowe obsługują AND, OR i frazy w cudzysłowie, np. "transport miejski".',
    )
    methods_col, limit_col = st.columns([2, 1])
    methods = methods_col.multiselect(
        "Metody", list(labels), format_func=labels.__getitem__, key=_widget_key(state, "methods"),
    )
    top_k = limit_col.slider("Wyniki na metodę", 1, 50, key=_widget_key(state, "top_k"))
    label, entity_query, entity = _entity_filter(services.entities, state)
    state.update(query=query, top_k=top_k, methods=methods, entity_label=label,
                 entity_query=entity_query, entity=entity)

    if not query.strip():
        return
    selected_methods = [name for name in labels if name in methods]
    if not selected_methods:
        st.info("Wybierz przynajmniej jedną metodę.")
        return

    doc_filter = None
    if entity is not None:
        doc_filter = services.entities.doc_ids_with(*entity)
    elif label is not None:
        doc_filter = services.entities.doc_ids_with(label=label)
    if doc_filter is not None:
        st.caption(f"Dokumenty spełniające filtr encji: {len(doc_filter)}")

    rankings: dict[str, list[SearchResult]] = {}
    errors = {}
    with st.spinner("Wyszukiwanie dokumentów…"):
        for method in selected_methods:
            try:
                rankings[method] = services.search(method, query, top_k, doc_filter)
            except SemanticSearchError as exc:
                errors[method] = str(exc)
    results_tab, comparison_tab = st.tabs(["Wyniki", "Porównanie"])
    with results_tab:
        for col, method in zip(st.columns(len(selected_methods)), selected_methods, strict=True):
            with col:
                st.subheader(labels[method])
                if method in errors:
                    st.warning(errors[method])
                else:
                    _render_results(rankings[method], method)
    with comparison_tab:
        _render_comparison(rankings, labels, top_k)
