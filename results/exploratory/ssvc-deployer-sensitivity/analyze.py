"""Enumerate exposure sensitivity from two public CERT/CC tables offline."""
import argparse
from collections import Counter
import csv
import hashlib
from itertools import combinations, product
import json
from pathlib import Path

REVISION = '357db3ec7c35d9ea17d79db8faa9b82a9a2df659'
SOURCE = f'https://raw.githubusercontent.com/CERTCC/SSVC/{REVISION}/'
FILES = (
    ('data/csv/ssvc/deployer_patch_application_priority_1_0_0.csv',
     '68491dc72505bf0703f32d8a278fc59cdaee4f515922633312bf4cc67f1b1aab'),
    ('docs/ssvc-calc/Deployer.json',
     '07b8ee634a2c59368558a30d2c73e3803a434f62c5a77e6333240a32e96c8051'),
)
COLUMNS = ('Exploitation', 'Exposure', 'Automatable', 'Human Impact', 'Priority')
EXPLOITATION = ('none', 'public poc', 'active')
EXPOSURE = ('small', 'controlled', 'open')
AUTOMATABLE = ('no', 'yes')
HUMAN_IMPACT = ('low', 'medium', 'high', 'very high')
ACTIONS = ('defer', 'scheduled', 'out-of-cycle', 'immediate')


def verified_text(path, source):
    relative_url, expected_sha = source
    data = path.read_bytes()
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f'Unexpected SHA-256 for {path}: {actual_sha}')
    return data.decode('utf-8'), {'url': SOURCE + relative_url, 'sha256': actual_sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('official_csv', type=Path)
    parser.add_argument('calculator_json', type=Path)
    args = parser.parse_args()
    csv_text, csv_source = verified_text(args.official_csv, FILES[0])
    json_text, json_source = verified_text(args.calculator_json, FILES[1])

    official = [tuple(row[1:]) for row in list(csv.reader(csv_text.splitlines()))[1:]]
    calculator = json.loads(json_text)
    normalized = []
    for row in calculator['decisions_table']:
        values = [row[column] for column in COLUMNS]
        if values[0] == 'poc':
            values[0] = 'public poc'
        normalized.append(tuple(values))
    if Counter(official) != Counter(normalized):
        raise ValueError('CSV and calculator decision rows differ')

    decision = {row[:-1]: row[-1] for row in official}
    expected = set(product(EXPLOITATION, EXPOSURE, AUTOMATABLE, HUMAN_IMPACT))
    if (len(decision) != len(official) or decision.keys() != expected
            or set(decision.values()) != set(ACTIONS)):
        raise ValueError('Unexpected decision coverage, duplicate row, or action')

    groups = []
    for exploitation, automatable, impact in product(EXPLOITATION, AUTOMATABLE, HUMAN_IMPACT):
        priorities = {level: decision[exploitation, level, automatable, impact] for level in EXPOSURE}
        groups.append({
            'exploitation': exploitation, 'automatable': automatable, 'human_impact': impact,
            'priority_by_exposure': priorities, 'changed': len(set(priorities.values())) > 1,
        })
    comparisons = []
    for before, after in combinations(EXPOSURE, 2):
        counts = Counter((group['priority_by_exposure'][before],
                          group['priority_by_exposure'][after]) for group in groups)
        comparisons.append({
            'from_exposure': before, 'to_exposure': after,
            'changed': sum(count for (first, second), count in counts.items() if first != second),
            'unchanged': sum(count for (first, second), count in counts.items() if first == second),
            'action_transitions': [
                {'from': first, 'to': second, 'count': count}
                for (first, second), count in sorted(counts.items())
            ],
        })
    changed = sum(group['changed'] for group in groups)
    result = {
        'status': 'exploratory_pending_methodology_approval',
        'certcc_commit': REVISION,
        'sources': [csv_source, json_source],
        'calculator_title': calculator['title'],
        'calculator_format_version': calculator['version'],
        'official_csv_header': next(csv.reader(csv_text.splitlines())),
        'rowwise_equivalence_after_poc_label_normalization': True,
        'valid_combinations': len(decision),
        'total_groups': len(groups),
        'changed_groups': changed,
        'unchanged_groups': len(groups) - changed,
        'pairwise_comparisons': comparisons,
        'groups': groups,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
