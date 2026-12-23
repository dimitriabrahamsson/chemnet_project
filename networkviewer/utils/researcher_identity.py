"""Tell apart the researchers behind each author name.

``main`` lists each study's authors ("Last, First" pairs) and one affiliation
entry per author. The researcher search used to make one profile per
(name, affiliation string). That split one person into dozens of profiles,
one per spelling of their address, and lumped different people who share a
name into the same pile. This module groups author occurrences into people:

1. Names are put in blocks by family name and first initial, so "Cousins, I.",
   "Cousins, Ian" and "Cousins, Ian T." can be the same person.
2. Within a block, occurrences are joined when they carry the same ORCID iD
   (from CrossRef, ``data/crossref_authors.csv.gz``), share a co-author, or
   list the same department or institution.
3. Two occurrences are never joined when their ORCID iDs differ, their first
   names differ ("Ian" / "Ivan"), or their middle initials differ.

Affiliations are attributed per author. Before about 2011, ACS deposited
one combined address block for a paper and CrossRef repeats it for every
author ("Stockholm University, ..., and E. I. du Pont de Nemours & Co., ...").
Such a block says where the authors as a group worked, not where each one
did, so it is not shown as a researcher's affiliation
(``shared_affiliation_block``).
"""
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import pandas as pd

ORCID_FILE = Path(__file__).resolve().parents[2] / 'data' / 'crossref_authors.csv.gz'

# Words that make an address segment name an organisation, not a street,
# city or department. Matched case-insensitively at word starts.
_ANCHOR_WORDS = re.compile(
    r'\b(universit|univ\b|college|institut|eth\b|epfl|eawag|laborator|centre|center|'
    r'agency|ministry|academy|museum|hospital|survey|inc\b|corp|company|co\.|ltd|gmbh|'
    r'\bag\b|s\.a\.|llc|niva|nilu|ineris|rivm|cnrs|inra|csiro|usgs|epa\b|noaa|nist|'
    r'environment canada|health canada|fisheries and oceans|consult|research council|'
    r'service|administration|organi[sz]ation|foundation|nasa)',
    re.IGNORECASE,
)
# A family name used this few times in the data rarely belongs to two
# people with the same first name.
RARE_FAMILY_NAME = 40
_US_ZIP = re.compile(r'\b\d{5}(?:-\d{4})?\b')
_JOINED_BLOCK = re.compile(r',\s+and\s+|;\s*')
_NON_WORD = re.compile(r'[^a-z0-9 ]+')
_DIGITS = re.compile(r'\b[a-z]*\d[\w-]*\b')
_SPACES = re.compile(r'\s+')


def fold(text):
    """Lower case, accents removed, punctuation turned into spaces."""
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = text.replace('ß', 'ss').replace('ø', 'o').replace('æ', 'ae').replace('ł', 'l')
    return _SPACES.sub(' ', _NON_WORD.sub(' ', text)).strip()


@lru_cache(maxsize=None)
def split_name(name):
    """"Cousins, Ian T." -> ("cousins", ("ian", "t"))."""
    family, _, given = str(name or '').partition(',')
    # "Wei-Ning" is one given name, not "Wei" plus a middle name.
    given = re.sub(r'(?<=\w)[-\u2010-\u2015](?=\w)', '', given)
    return fold(family), tuple(fold(given).split())


def given_compatible(a, b):
    """Can given names ``a`` and ``b`` (token lists) be the same person's?

    First names must agree ("ian" ~ "i", not "ian" ~ "ivan"). Middle names
    are compared only when both are written: an initial must start the
    other ("t" ~ "thomas"), two full names must be equal.
    """
    if not a or not b:
        return True
    for x, y in zip(a, b):
        if len(x) == 1 or len(y) == 1:
            if x[0] != y[0]:
                return False
        elif x != y:
            return False
    return True


def is_multi_institution(affiliation):
    """Does one affiliation string list more than one place?"""
    text = str(affiliation or '')
    if _JOINED_BLOCK.search(text):
        return True
    places = len(_US_ZIP.findall(text))
    return places >= 2


def shared_affiliation_block(authors, affiliations):
    """True when a study repeats one combined address block for every author.

    That is how ACS deposited pre-2011 papers: the block lists every
    author's institution, so it can't be tied to any one author.
    """
    named = [name for name in authors if name]
    entries = [entry for entry in affiliations[:len(authors)] if entry]
    if len(named) < 2 or len(entries) < len(named):
        return False
    return len(set(entries)) == 1 and is_multi_institution(entries[0])


@lru_cache(maxsize=None)
def institution_keys(affiliation):
    """Organisation segments of an address, folded, numbers removed."""
    keys = set()
    for segment in re.split(r'[,;]|\band\b', str(affiliation or '')):
        if _ANCHOR_WORDS.search(segment):
            key = _SPACES.sub(' ', _DIGITS.sub(' ', fold(segment))).strip()
            if len(key) >= 4:
                keys.add(key)
    return frozenset(keys)


def clear_name_caches():
    """Free the parsing caches once the tables are built."""
    split_name.cache_clear()
    institution_keys.cache_clear()


class _Groups:
    """Union-find over occurrence ids, keeping each group's ORCIDs and names."""

    def __init__(self, orcids, givens):
        self.parent = list(range(len(orcids)))
        self.orcids = [{o} if o else set() for o in orcids]
        self.givens = [[g] for g in givens]

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def can_join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return False
        if self.orcids[a] and self.orcids[b] and self.orcids[a] != self.orcids[b]:
            return False
        return all(given_compatible(x, y) for x in self.givens[a] for y in self.givens[b])

    def join(self, a, b):
        if not self.can_join(a, b):
            return False
        a, b = self.find(a), self.find(b)
        if len(self.givens[a]) < len(self.givens[b]):
            a, b = b, a
        self.parent[b] = a
        self.orcids[a] |= self.orcids[b]
        # Keep one copy of each distinct given-name form.
        seen = {tuple(g) for g in self.givens[a]}
        self.givens[a].extend(g for g in self.givens[b] if tuple(g) not in seen)
        return True


def load_orcids(path=ORCID_FILE):
    """{doi: {position: (family, orcid)}} from the CrossRef author file."""
    path = Path(path)
    if not path.exists():
        return {}
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, compression='gzip')
    frame = frame[frame['ORCID'] != '']
    orcids = defaultdict(dict)
    for doi, position, family, orcid in zip(frame['DOI'], frame['Position'], frame['Family'], frame['ORCID']):
        orcids[doi.strip().lower()][int(position)] = (fold(family), orcid)
    return dict(orcids)


def _orcid_for(study_orcids, index, family):
    """The iD of author ``index``; by family name if the positions disagree."""
    hit = study_orcids.get(index)
    if hit and hit[0] == family:
        return hit[1]
    same = [orcid for other_family, orcid in study_orcids.values() if other_family == family]
    return same[0] if len(same) == 1 else ''


def occurrences(main, authors, affiliations, orcids=None):
    """One record per (study, author): name, own affiliation, ORCID."""
    orcids = orcids or {}
    dois = [str(doi).strip().lower() for doi in main['DOI']] if 'DOI' in main.columns else [''] * len(main)
    years = list(main['Year']) if 'Year' in main.columns else [None] * len(main)
    records = []
    for position, (study_authors, study_affiliations) in enumerate(zip(authors, affiliations)):
        shared = shared_affiliation_block(study_authors, study_affiliations)
        study_orcids = orcids.get(dois[position], {})
        for index, name in enumerate(study_authors):
            if not name:
                continue
            affiliation = study_affiliations[index] if index < len(study_affiliations) else ''
            family, given = split_name(name)
            records.append({
                'study': position,
                'index': index,
                'name': name,
                'family': family,
                'given': given,
                'affiliation': '' if shared else affiliation,
                'shared_block': affiliation if shared else '',
                'orcid': _orcid_for(study_orcids, index, family) if study_orcids else '',
                'year': years[position],
            })
    return records


def assign_identities(records, authors):
    """Give every record a ``person`` id; records of one person share it.

    Records are grouped within blocks of family name and first initial.
    """
    blocks = defaultdict(list)
    for i, record in enumerate(records):
        initial = record['given'][0][0] if record['given'] else ''
        blocks[(record['family'], initial)].append(i)

    family_counts = Counter(record['family'] for record in records)
    next_id = 0
    for (family, initial), members in blocks.items():
        groups = _Groups([records[i]['orcid'] for i in members], [records[i]['given'] for i in members])
        local = {i: k for k, i in enumerate(members)}

        # 1. Same ORCID.
        by_orcid = defaultdict(list)
        for i in members:
            if records[i]['orcid']:
                by_orcid[records[i]['orcid']].append(local[i])
        for ids in by_orcid.values():
            for other in ids[1:]:
                groups.join(ids[0], other)

        # 2. Shared co-author or institution, strongest evidence first.
        by_coauthor = defaultdict(list)
        by_place = defaultdict(list)
        for i in members:
            record = records[i]
            for index, other in enumerate(authors[record['study']]):
                if other and index != record['index']:
                    # Full first name: "Zhang, Y." is too many people to vouch for anyone.
                    other_family, other_given = split_name(other)
                    if other_given and len(other_given[0]) > 1:
                        by_coauthor[(other_family, other_given[0])].append(local[i])
            for key in institution_keys(record['affiliation'] or ''):
                by_place[key].append(local[i])
        for index in (by_coauthor, by_place):
            for ids in index.values():
                for other in ids[1:]:
                    groups.join(ids[0], other)

        # 3. An occurrence with nothing of its own to go on (no ORCID, no
        # affiliation of its own, no shared co-author) joins a person only
        # when the choice is clear: the one compatible person whose
        # institutions appear in the paper's combined address block, or else
        # the block's only compatible person with any evidence.
        roots = defaultdict(list)
        for k in range(len(members)):
            roots[groups.find(k)].append(k)
        places, evidence = {}, {}
        for root, ks in roots.items():
            keys = set()
            for k in ks:
                keys |= institution_keys(records[members[k]]['affiliation'] or '')
            places[root] = keys
            evidence[root] = bool(keys) or bool(groups.orcids[root])
        for root, ks in roots.items():
            if evidence[root]:
                continue
            candidates = [r for r in roots if evidence[r] and groups.can_join(r, root)]
            hinted = set()
            for k in ks:
                hinted |= institution_keys(records[members[k]]['shared_block'] or '')
            near = [r for r in candidates if places[r] & hinted]
            if len(near) == 1:
                groups.join(near[0], root)
            elif not hinted and len(candidates) == 1:
                groups.join(candidates[0], root)
            elif hinted and not near and len(candidates) == 1:
                groups.join(candidates[0], root)

        # 4. A rare family name with the same full first name is taken to be
        # one person ("Abrahamsson, Dimitri" at Stockholm and at UCSF), unless
        # their ORCID iDs or middle names differ. Common names ("Wang, Wei")
        # need evidence from the steps above.
        if family_counts[family] <= RARE_FAMILY_NAME:
            by_first = defaultdict(list)
            for k in range(len(members)):
                given = records[members[k]]['given']
                if given and len(given[0]) > 1:
                    by_first[given[0]].append(k)
            for ks in by_first.values():
                for other in ks[1:]:
                    groups.join(ks[0], other)

        ids = {}
        for k, i in enumerate(members):
            root = groups.find(k)
            if root not in ids:
                ids[root] = next_id
                next_id += 1
            records[i]['person'] = ids[root]
    return records


def _display_name(names):
    """The fullest common spelling: most given-name letters, then most used."""
    counts = Counter(names)
    return max(counts, key=lambda name: (len(split_name(name)[1]) and len(name), counts[name]))


def person_table(records):
    """One row per person, ordered by number of studies."""
    people = defaultdict(list)
    for record in records:
        people[record['person']].append(record)
    rows = []
    for person, items in people.items():
        studies = list(dict.fromkeys(item['study'] for item in items))
        own = Counter(item['affiliation'] for item in items if item['affiliation'])
        latest = {}
        for item in items:
            if item['affiliation']:
                year = item['year'] if item['year'] is not None and not pd.isna(item['year']) else 0
                latest[item['affiliation']] = max(latest.get(item['affiliation'], 0), int(year))
        # Most used first; ties go to the most recent.
        affiliations = sorted(own, key=lambda a: (-own[a], -latest.get(a, 0)))
        shared = list(dict.fromkeys(item['shared_block'] for item in items if item['shared_block']))
        orcids = Counter(item['orcid'] for item in items if item['orcid'])
        years = [int(item['year']) for item in items if item['year'] is not None and not pd.isna(item['year'])]
        names = [item['name'] for item in items]
        rows.append({
            'Person': person,
            'Researcher': _display_name(names),
            'Names': list(dict.fromkeys(names)),
            'ORCID': orcids.most_common(1)[0][0] if orcids else '',
            'Affiliation': affiliations[0] if affiliations else '',
            'Affiliations': affiliations,
            'SharedAffiliations': shared,
            'Papers': studies,
            'StudyCount': len(studies),
            'FirstYear': min(years) if years else None,
            'LastYear': max(years) if years else None,
        })
    return rows
