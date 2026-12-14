from collections import defaultdict
from dataclasses import dataclass

from rdflib import Graph
from rdflib.namespace import RDF, RDFS, SKOS

from ..rdf import LEMON_ETY, ONTOLEX, text_key

LSJ_LINK_TYPES = [("exact", SKOS.exactMatch), ("broad", SKOS.broadMatch), ("related", SKOS.relatedMatch)]


@dataclass(frozen=True)
class Etymon:
    iri: str
    greek: str
    latin: str
    compound: bool
    lsj_match: str
    lsj_urns: tuple


def is_subterm(predicate):
    return str(predicate).endswith("decomp:subterm") or str(predicate).endswith("decomp#subterm")


def connected_etymons(etymon, related):
    connected, waiting = set(), [etymon]
    while waiting:
        current = waiting.pop()
        if current not in connected:
            connected.add(current)
            waiting += related[current]
    return connected


def latin_words_by_etymon(graph):
    latin_words = defaultdict(set)
    for entry in graph.subjects(RDF.type, ONTOLEX.LexicalEntry):
        word = graph.value(entry, RDFS.label)
        for etymology in graph.objects(entry, LEMON_ETY.etymology):
            for etymon in graph.objects(etymology, LEMON_ETY.etymon):
                latin_words[etymon].add(str(word))
    related = defaultdict(set)
    for etymon, predicate, other in graph:
        if is_subterm(predicate) or predicate == LEMON_ETY.cognate:
            related[other].add(etymon)
            related[etymon].add(other)
    for etymon in list(related):
        if not latin_words[etymon]:
            latin_words[etymon] = set().union(
                *(latin_words[connected] for connected in connected_etymons(etymon, related)))
    return latin_words


def lsj_link(graph, etymon):
    for link_type, predicate in LSJ_LINK_TYPES:
        urns = tuple(sorted(str(urn) for urn in graph.objects(etymon, predicate)))
        if urns:
            return link_type, urns
    return "none", ()


def read_etymons(path):
    graph = Graph().parse(path, format="turtle")
    latin_words = latin_words_by_etymon(graph)
    compounds = {subject for subject, predicate, _object in graph if is_subterm(predicate)}
    etymons = []
    for etymon in sorted(graph.subjects(RDF.type, LEMON_ETY.Etymon), key=str):
        label = graph.value(etymon, RDFS.label)
        if label is None:
            continue
        lsj_match, lsj_urns = lsj_link(graph, etymon)
        etymons.append(Etymon(str(etymon), text_key(label), " ".join(sorted(latin_words.get(etymon, ()))),
                              etymon in compounds, lsj_match, lsj_urns))
    return etymons
