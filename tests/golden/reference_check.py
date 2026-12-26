from collections import Counter
from fractions import Fraction as F
from itertools import combinations
from math import comb

M = "ABCDEFGH"
Q = ("AB", "AC", "AD", "DE", "AF", "GH")

def subsets(s, k=None):
    for j in range(len(s) + 1):
        if k is None or k == j:
            for row in combinations(s, j):
                yield "".join(row)

def union(a, b):
    return "".join(sorted(set(a) | set(b)))

def law(a, b, c):
    assert a + b + c == 100
    return tuple(F(x * j, 300) for x in (a, b, c) for j in (2, 1))

def dot(p, u):
    assert len(p) == len(u)
    return sum(x * y for x, y in zip(p, u))

def cell(s, pair, rho):
    return (F(1), rho, F(0))[len(set(pair) - set(s))]

def matrix(rho):
    return {s: tuple(cell(s, q, rho) for q in Q) for s in subsets(M)}

def credit(target, values, players):
    # With one player this is Shapley. With two it is the pairwise SII.
    assert len(players) in (1, 2) and set(players) <= set(target)
    others = "".join(i for i in target if i not in players)
    ans = F(0)
    for c in subsets(others):
        delta = sum((-1)**(len(players)-len(z)) * values[union(c, z)]
                    for z in subsets(players))
        ans += delta * F(1, (len(others)+1) * comb(len(others), len(c)))
    return ans

def winners(scores):
    best = max(scores.values())
    return best, tuple(sorted(s for s, x in scores.items() if x == best))

triples = tuple(subsets(M, 3))
down = {a for s in triples for a in subsets(s)}
swaps = [(s, t) for s, t in combinations(triples, 2)
         if len(set(s) & set(t)) == 2]
assert (len(triples), len(down), len(swaps)) == (56, 93, 420)
assert (len(triples)*6, len(down)*6, 2**len(M)*6) == (336, 558, 1536)

laws = (law(80, 10, 10), law(45, 45, 10), law(10, 80, 10))
mixed = laws[1]
expected = {
    F(0):    (F(3,5),    ("ABD",),                    (21,226,173), F(2,15)),
    F(1,2):  (F(47,60),  ("ABD",),                    (105,225,90), F(11,180)),
    F(9,10): (F(93,100), ("ABD","ADG","ADH"),         (86,276,58), F(7,900)),
    F(1):    (F(1),      ("ADG","ADH","AEG","AEH"),  (58,269,93), F(0)),
}
for r, expected_row in expected.items():
    u = matrix(r)
    rows = [{s: dot(p, u[s]) for s in triples} for p in laws]
    pub, mix, rec = rows
    values = {s: dot(mixed, v) for s, v in u.items()}
    best, ids = winners(mix)
    hindsight = dot(mixed, tuple(max(u[s][j] for s in triples)
                                 for j in range(len(Q))))
    assert hindsight == 1
    counts = Counter()
    for s, t in swaps:
        product = (pub[s]-pub[t]) * (rec[s]-rec[t])
        counts["flip" if product < 0 else "same" if product else "tie"] += 1
    tally = tuple(counts[k] for k in ("flip", "same", "tie"))
    adapted = sum(max(row.values()) for row in rows) / 3
    common = max(sum(row[s] for row in rows) / 3 for s in triples)
    assert (best, ids, tally, adapted-common) == expected_row
    assert mix["ABD"] == F(3,5) + F(11,30)*r
    assert mix["ADG"] == F(3,10) + F(7,10)*r
    global_credit = [credit(M, values, i) for i in M]
    assert global_credit == [F(x,120) for x in (49,18,9,27,9,4,2,2)]
    for s in triples:
        assert sum(credit(s, values, i) for i in s) == values[s]-values[""]
        quadratic = sum(w*(r*len(set(s) & set(q)) +
                          (1-2*r)*int(set(q) <= set(s)))
                        for w, q in zip(mixed, Q))
        assert quadratic == mix[s]
    pair_game = {s: u[s][0] for s in subsets("AB")}
    assert credit("AB", pair_game, "A") == F(1,2)
    assert credit("AB", pair_game, "AB") == 1-2*r
    if r == 0:
        assert winners(pub) == (F(4,5), ("ABC",))
        assert winners(rec) == (F(4,5), ("ADE",))
        assert mix["ABC"] == mix["ADE"] == F(9,20)
        assert mix["FGH"] == F(1,30)
        assert sum(mix.values()) / 56 == F(6,56)
        assert [credit("ABD",values,i) for i in "ABD"] == [F(6,20),F(3,20),F(3,20)]
        assert [credit("ABD",values,p) for p in ("AB","AD","BD")] == [F(3,10),F(3,10),0]
    print(r, ids, best, tally, adapted-common)

r = F(19,20)
assert winners({s: dot(mixed,u) for s,u in matrix(r).items() if len(s)==3}) == (
    F(193,200), ("ADG","ADH"))
three_way = {s: F(s=="ABC") for s in subsets("ABC")}
assert credit("ABC", three_way, "A") == F(1,3)
assert credit("ABC", three_way, "AB") == F(1,2)
print("Reference checks passed.")
