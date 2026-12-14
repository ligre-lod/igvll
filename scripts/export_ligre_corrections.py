import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

REPOSITORY_DIRECTORY = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPOSITORY_DIRECTORY))

from igvll_to_ligre import settings
from igvll_to_ligre.linking.decisions import Decision, reviewed_words
from igvll_to_ligre.pipeline import decision_paths
from igvll_to_ligre.sources.ligre import LemmaBank

COLUMNS = ["action", "ligre_id", "lemma", "pos", "gender", "new_lemma", "new_pos", "new_gender", "replaced_by",
           "reason", "evidence", "submitted_by"]
ACTION_ORDER = ("correct", "add", "add-wr", "add-variant")


def read_arguments():
    parser = argparse.ArgumentParser(description="Write the LiGre changes in the decision files in review/ as a LiGre "
                                                 "corrections file.")
    parser.add_argument("--review-dir", type=Path, default=settings.DEFAULT_REVIEW_DIRECTORY)
    parser.add_argument("--ligre", type=Path, default=settings.DEFAULT_LIGRE_TURTLE,
                        help="the LiGre dump the decisions refer to")
    parser.add_argument("--output", type=Path, default=settings.LIGRE_CORRECTIONS_PATH)
    parser.add_argument("--submitted-by", default=settings.LINKSET_CREATORS[0]["iri"])
    return parser.parse_args()


def evidence_of(words):
    attested = "; ".join(sorted({f"{word.greek} (Latin {word.latin}, {word.etymon})" for word in words}))
    links = " ".join(sorted({word.lsj_link for word in words if word.lsj_link}))
    return f"IGVLL ({settings.IGVLL_REPOSITORY_URL}): {attested}" + (f"; LSJ {links}" if links else "")


def change_of(word):
    if word.decision is Decision.WR:
        return ("add-wr", word.ligre_id, word.spelling)
    if word.decision is Decision.CORRECT_LIGRE:
        return ("correct", word.ligre_id, word.spelling, word.pos, word.gender)
    if word.decision in (Decision.LV, Decision.NEW):
        return ("add", word.spelling, word.pos, word.gender, word.ligre_id if word.decision is Decision.LV else "")
    return None


def group_changes(words):
    groups, by_target, errors = {}, {}, []
    for word in words:
        change = change_of(word)
        if change is None:
            continue
        target = change[:2] if change[0] != "add" else change[:4]
        if target in by_target and by_target[target] != change:
            errors.append(f"{word.where}: another row gives {target} another change")
        by_target[target] = change
        groups.setdefault(change, []).append(word)
    if errors:
        raise SystemExit("\n".join(errors))
    return groups


def current_values(lemma_bank, ligre_id):
    lemma = lemma_bank.lemma(ligre_id)
    return {"ligre_id": ligre_id, "lemma": lemma.label, "pos": lemma.tag, "gender": lemma.gender}


def written_form_rows(lemma_bank, ligre_id, spelling):
    if lemma_bank.has_written_form(ligre_id, spelling):
        return
    yield {"action": "add-wr", **current_values(lemma_bank, ligre_id), "new_lemma": spelling,
           "reason": "spelling missing from LiGre"}


def correct_rows(lemma_bank, ligre_id, spelling, pos, gender):
    current = current_values(lemma_bank, ligre_id)
    if (current["lemma"], current["pos"], current["gender"]) == (spelling, pos, gender):
        return
    yield {"action": "correct", **current, "new_lemma": spelling, "new_pos": pos, "new_gender": gender,
           "reason": "wrong spelling in LiGre"}


def added_lemma_rows(lemma_bank, spelling, pos, gender, variant_of):
    new_values = {"new_lemma": spelling, "new_pos": pos, "new_gender": gender}
    existing = lemma_bank.lemma_with(spelling, pos, gender)
    if not existing:
        yield {"action": "add", **new_values, "reason": "lemma missing from LiGre"}
    if variant_of and not (existing and lemma_bank.are_variants(existing.lemma_id, variant_of)):
        yield {"action": "add-variant", **current_values(lemma_bank, variant_of), **new_values,
               "reason": "another inflected form of the same word, used as lemma"}


ROWS_BY_ACTION = {"add-wr": written_form_rows, "correct": correct_rows, "add": added_lemma_rows}


def correction_rows(groups, lemma_bank, submitted_by):
    rows, already_in_ligre = [], 0
    for (action, *values), words in groups.items():
        new_rows = list(ROWS_BY_ACTION[action](lemma_bank, *values))
        expected = 2 if action == "add" and values[-1] else 1
        already_in_ligre += expected - len(new_rows)
        rows += [{**row, "evidence": evidence_of(words), "submitted_by": submitted_by} for row in new_rows]
    return sorted(rows, key=lambda row: ACTION_ORDER.index(row["action"])), already_in_ligre


def main():
    arguments = read_arguments()
    lemma_bank = LemmaBank.from_turtle(arguments.ligre)
    words = reviewed_words(decision_paths(arguments.review_dir), lemma_bank)
    rows, already_in_ligre = correction_rows(group_changes(words), lemma_bank, arguments.submitted_by)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    with arguments.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(row["action"] for row in rows)
    print(f"Wrote {len(rows)} LiGre corrections to {arguments.output}: "
          + ", ".join(f"{counts[action]} {action}" for action in ACTION_ORDER)
          + f"; {already_in_ligre} changes are already in the LiGre dump and left out")


if __name__ == "__main__":
    main()
