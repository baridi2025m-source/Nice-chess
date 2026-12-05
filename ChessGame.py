# -*- coding: utf-8 -*-
"""
ROYAL CHESS  -  Pydroid 3
لعبة شطرنج ملكية: 2D كلاسيكي + 3D حقيقي بالمنظور

التشغيل: افتح الملف في Pydroid 3 واضغط زر التشغيل.
(إذا لم تكن pygame مثبتة: Pydroid > القائمة > Pip > اكتب pygame > Install)
"""
import math
import os
import random
import sys
import threading
import time

# ============================================================
#                       محرك الشطرنج
# ============================================================
# المربع = صف*8 + عمود  ،  الصف 0 هو الصف الثامن (جهة الأسود)
FILES = "abcdefgh"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
WSET = set("PNBRQK")
BSET = set("pnbrqk")
KIND = {c: c.lower() for c in "PNBRQKpnbrqk"}
VAL = {"p": 100, "n": 320, "b": 330, "r": 500, "q": 900, "k": 0}
CMASK = [15] * 64
CMASK[60], CMASK[63], CMASK[56] = 12, 14, 13
CMASK[4], CMASK[7], CMASK[0] = 3, 11, 7
MATE = 100000


def sq_name(s):
    return FILES[s & 7] + str(8 - (s >> 3))


def _build_tables():
    kn = [[] for _ in range(64)]
    kg = [[] for _ in range(64)]
    rr_ = [[] for _ in range(64)]
    br_ = [[] for _ in range(64)]
    pa = [[[] for _ in range(64)] for _ in range(2)]
    for s in range(64):
        r, c = divmod(s, 8)
        for dr, dc in ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)):
            a, b = r + dr, c + dc
            if 0 <= a < 8 and 0 <= b < 8:
                kn[s].append(a * 8 + b)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                a, b = r + dr, c + dc
                if (dr or dc) and 0 <= a < 8 and 0 <= b < 8:
                    kg[s].append(a * 8 + b)
        for tbl, dirs in ((rr_, ((1, 0), (-1, 0), (0, 1), (0, -1))),
                          (br_, ((1, 1), (1, -1), (-1, 1), (-1, -1)))):
            for dr, dc in dirs:
                ray = []
                a, b = r + dr, c + dc
                while 0 <= a < 8 and 0 <= b < 8:
                    ray.append(a * 8 + b)
                    a += dr
                    b += dc
                if ray:
                    tbl[s].append(tuple(ray))
        for dc in (-1, 1):
            if r - 1 >= 0 and 0 <= c + dc < 8:
                pa[0][s].append((r - 1) * 8 + c + dc)
            if r + 1 < 8 and 0 <= c + dc < 8:
                pa[1][s].append((r + 1) * 8 + c + dc)
    return kn, kg, rr_, br_, pa


KNIGHT_T, KING_T, ROOK_RAYS, BISHOP_RAYS, PAWN_ATT = _build_tables()


class Position:
    def __init__(self, fen=START_FEN):
        self.set_fen(fen)

    def set_fen(self, fen):
        parts = fen.split()
        self.b = [0] * 64
        for r, row in enumerate(parts[0].split("/")):
            c = 0
            for ch in row:
                if ch.isdigit():
                    c += int(ch)
                else:
                    self.b[r * 8 + c] = ch
                    c += 1
        self.turn = 0 if parts[1] == "w" else 1
        self.castling = 0
        for ch, bit in (("K", 1), ("Q", 2), ("k", 4), ("q", 8)):
            if ch in parts[2]:
                self.castling |= bit
        self.ep = -1
        if parts[3] != "-":
            self.ep = (8 - int(parts[3][1])) * 8 + FILES.index(parts[3][0])
        self.half = int(parts[4]) if len(parts) > 4 else 0
        self.full = int(parts[5]) if len(parts) > 5 else 1
        self.ksq = [self.b.index("K"), self.b.index("k")]

    def copy(self):
        p = Position.__new__(Position)
        p.b = self.b[:]
        p.turn, p.castling, p.ep = self.turn, self.castling, self.ep
        p.half, p.full = self.half, self.full
        p.ksq = self.ksq[:]
        return p

    def key(self):
        return (tuple(self.b), self.turn, self.castling, self.ep)

    # ---------- هل المربع مهاجَم ----------
    def attacked(self, sq, by):
        b = self.b
        if by == 0:
            P, N, B, R, Q, K = "PNBRQK"
        else:
            P, N, B, R, Q, K = "pnbrqk"
        for q in PAWN_ATT[1 - by][sq]:
            if b[q] == P:
                return True
        for q in KNIGHT_T[sq]:
            if b[q] == N:
                return True
        for q in KING_T[sq]:
            if b[q] == K:
                return True
        for ray in ROOK_RAYS[sq]:
            for q in ray:
                t = b[q]
                if t:
                    if t == R or t == Q:
                        return True
                    break
        for ray in BISHOP_RAYS[sq]:
            for q in ray:
                t = b[q]
                if t:
                    if t == B or t == Q:
                        return True
                    break
        return False

    def in_check(self):
        return self.attacked(self.ksq[self.turn], 1 - self.turn)

    # ---------- توليد الحركات (شبه قانونية) ----------
    def gen(self, caps=False):
        b = self.b
        us = self.turn
        own = WSET if us == 0 else BSET
        foe = BSET if us == 0 else WSET
        out = []
        for s in range(64):
            p = b[s]
            if not p or p not in own:
                continue
            k = KIND[p]
            if k == "p":
                d = -8 if us == 0 else 8
                last = 0 if us == 0 else 7
                start = 6 if us == 0 else 1
                o = s + d
                if not b[o]:
                    if (o >> 3) == last:
                        out.append((s, o, "q"))
                        if not caps:
                            out += [(s, o, "r"), (s, o, "b"), (s, o, "n")]
                    elif not caps:
                        out.append((s, o, ""))
                        if (s >> 3) == start and not b[o + d]:
                            out.append((s, o + d, ""))
                for q in PAWN_ATT[us][s]:
                    t = b[q]
                    if t and t in foe:
                        if (q >> 3) == last:
                            out.append((s, q, "q"))
                            if not caps:
                                out += [(s, q, "r"), (s, q, "b"), (s, q, "n")]
                        else:
                            out.append((s, q, ""))
                    elif not t and q == self.ep:
                        out.append((s, q, ""))
            elif k == "n" or k == "k":
                for q in (KNIGHT_T[s] if k == "n" else KING_T[s]):
                    t = b[q]
                    if not t:
                        if not caps:
                            out.append((s, q, ""))
                    elif t in foe:
                        out.append((s, q, ""))
            else:
                rays = []
                if k != "b":
                    rays = ROOK_RAYS[s]
                if k != "r":
                    rays = rays + BISHOP_RAYS[s]
                for ray in rays:
                    for q in ray:
                        t = b[q]
                        if not t:
                            if not caps:
                                out.append((s, q, ""))
                        else:
                            if t in foe:
                                out.append((s, q, ""))
                            break
        if not caps:
            c = self.castling
            if us == 0 and b[60] == "K":
                if (c & 1 and not b[61] and not b[62] and b[63] == "R"
                        and not self.attacked(60, 1) and not self.attacked(61, 1)
                        and not self.attacked(62, 1)):
                    out.append((60, 62, ""))
                if (c & 2 and not b[59] and not b[58] and not b[57] and b[56] == "R"
                        and not self.attacked(60, 1) and not self.attacked(59, 1)
                        and not self.attacked(58, 1)):
                    out.append((60, 58, ""))
            elif us == 1 and b[4] == "k":
                if (c & 4 and not b[5] and not b[6] and b[7] == "r"
                        and not self.attacked(4, 0) and not self.attacked(5, 0)
                        and not self.attacked(6, 0)):
                    out.append((4, 6, ""))
                if (c & 8 and not b[3] and not b[2] and not b[1] and b[0] == "r"
                        and not self.attacked(4, 0) and not self.attacked(3, 0)
                        and not self.attacked(2, 0)):
                    out.append((4, 2, ""))
        return out

    def legal(self):
        res = []
        us = self.turn
        for m in self.gen():
            u = self.make(m)
            if not self.attacked(self.ksq[us], 1 - us):
                res.append(m)
            self.unmake(u)
        return res

    # ---------- تنفيذ / تراجع ----------
    def make(self, m):
        b = self.b
        frm, to, promo = m
        p = b[frm]
        cap = b[to]
        us = self.turn
        u = [m, p, cap, self.castling, self.ep, self.half, self.full, None,
             self.ksq[0], self.ksq[1]]
        b[to] = p
        b[frm] = 0
        newep = -1
        k = KIND[p]
        if k == "p":
            if to == self.ep and not cap and (frm & 7) != (to & 7):
                cs = to + 8 if us == 0 else to - 8
                u[7] = (cs, b[cs])
                b[cs] = 0
            elif abs(to - frm) == 16:
                newep = (frm + to) >> 1
            if promo:
                b[to] = promo.upper() if us == 0 else promo
        elif k == "k":
            self.ksq[us] = to
            if to - frm == 2:
                b[frm + 1] = b[frm + 3]
                b[frm + 3] = 0
            elif frm - to == 2:
                b[frm - 1] = b[frm - 4]
                b[frm - 4] = 0
        self.castling &= CMASK[frm] & CMASK[to]
        self.ep = newep
        self.half = 0 if (k == "p" or cap or u[7]) else self.half + 1
        if us == 1:
            self.full += 1
        self.turn = 1 - us
        return u

    def unmake(self, u):
        m, p, cap, cas, ep, half, full, epc, k0, k1 = u
        frm, to, _ = m
        b = self.b
        self.turn = 1 - self.turn
        b[frm] = p
        b[to] = cap
        if epc:
            b[epc[0]] = epc[1]
        elif KIND[p] == "k":
            if to - frm == 2:
                b[frm + 3] = b[frm + 1]
                b[frm + 1] = 0
            elif frm - to == 2:
                b[frm - 4] = b[frm - 1]
                b[frm - 1] = 0
        self.castling, self.ep, self.half, self.full = cas, ep, half, full
        self.ksq[0], self.ksq[1] = k0, k1


def perft(pos, depth):
    if depth == 0:
        return 1
    n = 0
    us = pos.turn
    for m in pos.gen():
        u = pos.make(m)
        if not pos.attacked(pos.ksq[us], 1 - us):
            n += 1 if depth == 1 else perft(pos, depth - 1)
        pos.unmake(u)
    return n


# ============================================================
#                  تقييم الموقف + الذكاء الاصطناعي
# ============================================================
def _rows(txt):
    return [int(x) for x in txt.replace("\n", " ").split()]


_PST = {
    "p": _rows("""0 0 0 0 0 0 0 0  50 50 50 50 50 50 50 50  10 10 20 30 30 20 10 10
                  5 5 10 25 25 10 5 5  0 0 0 20 20 0 0 0  5 -5 -10 0 0 -10 -5 5
                  5 10 10 -20 -20 10 10 5  0 0 0 0 0 0 0 0"""),
    "n": _rows("""-50 -40 -30 -30 -30 -30 -40 -50  -40 -20 0 0 0 0 -20 -40
                  -30 0 10 15 15 10 0 -30  -30 5 15 20 20 15 5 -30
                  -30 0 15 20 20 15 0 -30  -30 5 10 15 15 10 5 -30
                  -40 -20 0 5 5 0 -20 -40  -50 -40 -30 -30 -30 -30 -40 -50"""),
    "b": _rows("""-20 -10 -10 -10 -10 -10 -10 -20  -10 0 0 0 0 0 0 -10
                  -10 0 5 10 10 5 0 -10  -10 5 5 10 10 5 5 -10
                  -10 0 10 10 10 10 0 -10  -10 10 10 10 10 10 10 -10
                  -10 5 0 0 0 0 5 -10  -20 -10 -10 -10 -10 -10 -10 -20"""),
    "r": _rows("""0 0 0 0 0 0 0 0  5 10 10 10 10 10 10 5  -5 0 0 0 0 0 0 -5
                  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5
                  -5 0 0 0 0 0 0 -5  0 0 0 5 5 0 0 0"""),
    "q": _rows("""-20 -10 -10 -5 -5 -10 -10 -20  -10 0 0 0 0 0 0 -10
                  -10 0 5 5 5 5 0 -10  -5 0 5 5 5 5 0 -5
                  0 0 5 5 5 5 0 -5  -10 5 5 5 5 5 0 -10
                  -10 0 5 0 0 0 0 -10  -20 -10 -10 -5 -5 -10 -10 -20"""),
}
_KMID = _rows("""-30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30
                 -30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30
                 -20 -30 -30 -40 -40 -30 -30 -20  -10 -20 -20 -20 -20 -20 -20 -10
                 20 20 0 0 0 0 20 20  20 30 10 0 0 10 30 20""")
_KEND = _rows("""-50 -40 -30 -20 -20 -30 -40 -50  -30 -20 -10 0 0 -10 -20 -30
                 -30 -10 20 30 30 20 -10 -30  -30 -10 30 40 40 30 -10 -30
                 -30 -10 30 40 40 30 -10 -30  -30 -10 20 30 30 20 -10 -30
                 -30 -30 0 0 0 0 -30 -30  -50 -30 -30 -30 -30 -30 -30 -50""")

TBL = {}
MATV = {}
for _k, _t in _PST.items():
    TBL[_k.upper()] = [VAL[_k] + _t[s] for s in range(64)]
    TBL[_k] = [-(VAL[_k] + _t[s ^ 56]) for s in range(64)]
    MATV[_k.upper()] = MATV[_k] = VAL[_k] if _k in "nbrq" else 0
TBL["K"] = [0] * 64
TBL["k"] = [0] * 64
MATV["K"] = MATV["k"] = 0


def evaluate(pos):
    """التقييم من وجهة نظر اللاعب الذي عليه الدور."""
    sc = 0
    mat = 0
    b = pos.b
    for s in range(64):
        p = b[s]
        if p:
            sc += TBL[p][s]
            mat += MATV[p]
    wk, bk = pos.ksq
    kt = _KEND if mat < 2600 else _KMID
    sc += kt[wk] - kt[bk ^ 56]
    return sc if pos.turn == 0 else -sc


class TimeUp(Exception):
    pass


class Searcher:
    def __init__(self, pos, max_depth, tlimit, noise):
        self.pos = pos
        self.max_depth = max_depth
        self.deadline = time.time() + tlimit
        self.noise = noise
        self.nodes = 0

    def order(self, moves):
        b = self.pos.b

        def score(m):
            v = b[m[1]]
            s = 0
            if v:
                s = 10 * VAL[KIND[v]] - VAL[KIND[b[m[0]]]] + 1000
            elif KIND[b[m[0]]] == "p" and (m[0] & 7) != (m[1] & 7):
                s = 1000 + 900
            if m[2] == "q":
                s += 800
            return -s
        moves.sort(key=score)
        return moves

    def qsearch(self, alpha, beta, qd):
        pos = self.pos
        self.nodes += 1
        stand = evaluate(pos)
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        if qd <= 0:
            return stand
        us = pos.turn
        for m in self.order(pos.gen(True)):
            u = pos.make(m)
            if pos.attacked(pos.ksq[us], 1 - us):
                pos.unmake(u)
                continue
            v = -self.qsearch(-beta, -alpha, qd - 1)
            pos.unmake(u)
            if v >= beta:
                return v
            if v > alpha:
                alpha = v
        return alpha

    def negamax(self, depth, alpha, beta, ply):
        self.nodes += 1
        if (self.nodes & 511) == 0 and time.time() > self.deadline:
            raise TimeUp()
        pos = self.pos
        if pos.half >= 100:
            return 0
        us = pos.turn
        chk = pos.attacked(pos.ksq[us], 1 - us)
        if chk and ply < 10:
            depth += 1
        if depth <= 0:
            return self.qsearch(alpha, beta, 4)
        legal = 0
        best = -MATE
        for m in self.order(pos.gen()):
            u = pos.make(m)
            if pos.attacked(pos.ksq[us], 1 - us):
                pos.unmake(u)
                continue
            legal += 1
            v = -self.negamax(depth - 1, -beta, -alpha, ply + 1)
            pos.unmake(u)
            if v > best:
                best = v
            if v > alpha:
                alpha = v
                if alpha >= beta:
                    break
        if legal == 0:
            return -(MATE - ply) if chk else 0
        return best

    def run(self):
        pos = self.pos
        moves = pos.legal()
        if not moves:
            return None
        if len(moves) == 1:
            return moves[0]
        random.shuffle(moves)
        moves = self.order(moves)
        best = moves[0]
        us = pos.turn
        for depth in range(1, self.max_depth + 1):
            scored = []
            alpha = -MATE
            try:
                for m in moves:
                    u = pos.make(m)
                    v = -self.negamax(depth - 1, -MATE, -alpha, 1)
                    pos.unmake(u)
                    v += random.randint(-self.noise, self.noise) if self.noise else 0
                    scored.append((v, m))
                    if v > alpha and not self.noise:
                        alpha = v
            except TimeUp:
                # أعد اللوحة إلى حالتها الأصلية
                break
            scored.sort(key=lambda x: -x[0])
            best = scored[0][1]
            moves = [m for _, m in scored]
            if scored[0][0] > MATE - 100:
                break
        return best


# (الاسم، أقصى عمق، الزمن بالثواني، العشوائية)
LEVELS = [("Easy", 1, 1.0, 70), ("Normal", 2, 2.0, 12),
          ("Hard", 4, 4.0, 0), ("Master", 6, 9.0, 0)]


def find_best_move(pos, level):
    name, depth, tl, noise = LEVELS[level]
    p = pos.copy()
    s = Searcher(p, depth, tl, noise)
    try:
        return s.run()
    except Exception:
        ms = pos.legal()
        return random.choice(ms) if ms else None


class AIThread(threading.Thread):
    def __init__(self, pos, level):
        threading.Thread.__init__(self)
        self.daemon = True
        self.pos = pos.copy()
        self.level = level
        self.result = None
        self.done = False

    def run(self):
        self.result = find_best_move(self.pos, self.level)
        self.done = True


# ============================================================
#                     منطق اللعبة الكامل
# ============================================================
class Game:
    def __init__(self, fen=START_FEN):
        self.pos = Position(fen)
        self.hist = []      # (move, undo, san, captured_piece)
        self.keys = [self.pos.key()]
        self._legal = None
        self.result = None  # (النص، السبب)
        self._update_result()

    def legal(self):
        if self._legal is None:
            self._legal = self.pos.legal()
        return self._legal

    def moves_from(self, sq):
        return [m for m in self.legal() if m[0] == sq]

    def in_check(self):
        return self.pos.in_check()

    def insufficient(self):
        b = self.pos.b
        others = [(s, p) for s, p in enumerate(b) if p and KIND[p] != "k"]
        if not others:
            return True
        if any(KIND[p] in "pqr" for _, p in others):
            return False
        if len(others) == 1:
            return True
        if all(KIND[p] == "b" for _, p in others):
            return len({((s >> 3) + (s & 7)) & 1 for s, _ in others}) == 1
        return False

    def _update_result(self):
        pos = self.pos
        self.result = None
        if not self.legal():
            if pos.in_check():
                w = "Black" if pos.turn == 0 else "White"
                self.result = (w + " wins", "Checkmate")
            else:
                self.result = ("Draw", "Stalemate")
        elif pos.half >= 100:
            self.result = ("Draw", "50-move rule")
        elif self.keys.count(self.keys[-1]) >= 3:
            self.result = ("Draw", "Threefold repetition")
        elif self.insufficient():
            self.result = ("Draw", "Insufficient material")

    def _san(self, m):
        pos = self.pos
        b = pos.b
        frm, to, promo = m
        p = b[frm]
        k = KIND[p]
        if k == "k" and abs(to - frm) == 2:
            return "O-O" if to > frm else "O-O-O"
        cap = b[to] or (k == "p" and (frm & 7) != (to & 7))
        if k == "p":
            s = (FILES[frm & 7] + "x" if cap else "") + sq_name(to)
            if promo:
                s += "=" + promo.upper()
            return s
        s = p.upper()
        others = [x for x in self.legal() if x[1] == to and x[0] != frm and b[x[0]] == p]
        if others:
            if all((x[0] & 7) != (frm & 7) for x in others):
                s += FILES[frm & 7]
            elif all((x[0] >> 3) != (frm >> 3) for x in others):
                s += str(8 - (frm >> 3))
            else:
                s += sq_name(frm)
        return s + ("x" if cap else "") + sq_name(to)

    def push(self, m):
        san = self._san(m)
        u = self.pos.make(m)
        captured = u[2] or (u[7][1] if u[7] else 0)
        self._legal = None
        self.keys.append(self.pos.key())
        self._update_result()
        if self.result and self.result[1] == "Checkmate":
            san += "#"
        elif self.pos.in_check():
            san += "+"
        self.hist.append((m, u, san, captured))
        return captured

    def pop(self):
        if not self.hist:
            return None
        m, u, san, cap = self.hist.pop()
        self.pos.unmake(u)
        self.keys.pop()
        self._legal = None
        self._update_result()
        return m

    def captured(self):
        """القطع المأخوذة: (التي أخذها الأبيض، التي أخذها الأسود)."""
        by_white, by_black = [], []
        for _, _, _, c in self.hist:
            if c:
                (by_white if c in BSET else by_black).append(c)
        order = "qrbnp"
        by_white.sort(key=lambda x: order.index(KIND[x]))
        by_black.sort(key=lambda x: order.index(KIND[x]))
        return by_white, by_black

    def material(self):
        """فرق المادة (موجب = الأبيض أفضل)."""
        t = 0
        for p in self.pos.b:
            if p and KIND[p] != "k":
                t += VAL[KIND[p]] if p in WSET else -VAL[KIND[p]]
        return t // 100


# ============================================================
#              الرسوم: ثيمات + قطع 2D + لوحة 2D
# ============================================================
import pygame

THEMES = [
    dict(name="Classic Wood", light=(240, 217, 181), dark=(176, 128, 88),
         frame=(70, 42, 22), frame2=(120, 76, 40), gold=(226, 188, 96),
         wp=(246, 240, 222), bp=(66, 56, 54), bg1=(34, 24, 18), bg2=(9, 6, 5), tex="wood"),
    dict(name="Emerald Marble", light=(228, 233, 226), dark=(56, 112, 86),
         frame=(14, 44, 34), frame2=(32, 84, 64), gold=(228, 192, 102),
         wp=(244, 246, 242), bp=(34, 38, 42), bg1=(10, 34, 26), bg2=(3, 10, 8), tex="marble"),
    dict(name="Midnight Royal", light=(156, 176, 214), dark=(44, 60, 112),
         frame=(18, 22, 50), frame2=(40, 50, 98), gold=(236, 194, 84),
         wp=(230, 234, 244), bp=(212, 166, 60), bg1=(20, 22, 50), bg2=(4, 5, 14), tex="marble"),
]


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def vgradient(w, h, top, bot):
    s = pygame.Surface((w, h))
    for y in range(h):
        pygame.draw.line(s, mix(top, bot, y / max(1, h - 1)), (0, y), (w, y))
    return s


class Fonts:
    cache = {}

    @classmethod
    def get(cls, size):
        size = max(8, int(size))
        if size not in cls.cache:
            cls.cache[size] = pygame.font.Font(None, size)
        return cls.cache[size]


def text(surf, s, size, color, pos, anchor="center", shadow=True):
    f = Fonts.get(size)
    img = f.render(s, True, color)
    r = img.get_rect()
    setattr(r, anchor, pos)
    if shadow:
        sh = f.render(s, True, (0, 0, 0))
        surf.blit(sh, (r.x + max(1, size // 18), r.y + max(1, size // 18)))
    surf.blit(img, r)
    return r


# ---------- صور القطع الكلاسيكية (متجهية، تُرسم مرة واحدة) ----------
_BASE = [("p", [(17, 92), (83, 92), (81, 83), (19, 83)]),
         ("p", [(25, 83), (75, 83), (70, 75), (30, 75)])]

SIL = {
    "p": [("c", 50, 27, 12), ("p", [(37, 41), (63, 41), (61, 47), (39, 47)]),
          ("p", [(41, 46), (59, 46), (68, 76), (32, 76)])] + _BASE,
    "r": [("p", [(27, 14), (27, 34), (73, 34), (73, 14), (63, 14), (63, 21),
                 (56, 21), (56, 14), (44, 14), (44, 21), (37, 21), (37, 14)]),
          ("p", [(30, 34), (70, 34), (66, 41), (34, 41)]),
          ("p", [(35, 40), (65, 40), (70, 76), (30, 76)])] + _BASE,
    "b": [("p", [(50, 8), (60, 17), (64, 29), (60, 38), (40, 38), (36, 29), (40, 17)]),
          ("c", 50, 8, 4), ("p", [(33, 38), (67, 38), (62, 46), (38, 46)]),
          ("p", [(41, 45), (59, 45), (68, 76), (32, 76)])] + _BASE,
    "q": [("p", [(24, 38), (21, 18), (34, 29), (38, 12), (46, 27), (50, 9), (54, 27),
                 (62, 12), (66, 29), (79, 18), (76, 38)]),
          ("c", 21, 16, 4), ("c", 38, 10, 4), ("c", 50, 8, 4), ("c", 62, 10, 4), ("c", 79, 16, 4),
          ("p", [(30, 37), (70, 37), (66, 44), (34, 44)]),
          ("p", [(38, 43), (62, 43), (72, 76), (28, 76)])] + _BASE,
    "k": [("p", [(46, 3), (54, 3), (54, 21), (46, 21)]), ("p", [(39, 10), (61, 10), (61, 16), (39, 16)]),
          ("p", [(26, 40), (23, 31), (31, 25), (42, 22), (58, 22), (69, 25), (77, 31), (74, 40)]),
          ("p", [(30, 39), (70, 39), (66, 46), (34, 46)]),
          ("p", [(38, 45), (62, 45), (72, 76), (28, 76)])] + _BASE,
    "n": [("p", [(28, 76), (31, 64), (40, 55), (42, 48), (33, 46), (26, 50), (17, 48),
                 (16, 42), (24, 32), (30, 26), (34, 13), (41, 20), (48, 11), (52, 22),
                 (62, 28), (72, 42), (76, 58), (72, 76)])] + _BASE,
}
DETAIL = {
    "p": [], "r": [((31, 34), (69, 34)), ((36, 56), (64, 56))],
    "b": [((50, 20), (58, 31)), ((37, 38), (63, 38))],
    "q": [((34, 37), (66, 37)), ((40, 58), (60, 58))],
    "k": [((35, 39), (65, 39)), ((40, 58), (60, 58))],
    "n": [((46, 24), (60, 32)), ((50, 36), (66, 48)), ((48, 44), (68, 58))],
}
KNIGHT_EYE = [("c", 31, 33, 2.4), ("c", 20, 43, 1.6)]


def make_piece_sprite(kind, white, size, theme):
    ss = 3
    N = size * ss
    sc = N / 100.0
    surf = pygame.Surface((N, N), pygame.SRCALPHA)
    fill = theme["wp"] if white else theme["bp"]
    outline = shade(fill, 0.28) if white else shade(fill, 0.22)
    if not white and theme["bp"][0] < 90:
        outline = (8, 8, 10)
    t = max(2, int(N * 0.026))
    parts = SIL[kind]

    def P(pt):
        return (int(pt[0] * sc), int(pt[1] * sc))

    for part in parts:
        if part[0] == "p":
            pts = [P(p) for p in part[1]]
            pygame.draw.polygon(surf, outline, pts)
            for i in range(len(pts)):
                a, b = pts[i], pts[(i + 1) % len(pts)]
                pygame.draw.line(surf, outline, a, b, 2 * t)
                pygame.draw.circle(surf, outline, a, t)
        else:
            pygame.draw.circle(surf, outline, P((part[1], part[2])), int(part[3] * sc) + t)
    for part in parts:
        if part[0] == "p":
            pygame.draw.polygon(surf, fill, [P(p) for p in part[1]])
        else:
            pygame.draw.circle(surf, fill, P((part[1], part[2])), int(part[3] * sc))
    # تفاصيل
    for a, b in DETAIL[kind]:
        pygame.draw.line(surf, outline, P(a), P(b), max(2, t // 2 + 1))
    if kind == "n":
        for e in KNIGHT_EYE:
            pygame.draw.circle(surf, outline, P((e[1], e[2])), max(2, int(e[3] * sc)))
    # تظليل أسطواني (يسار فاتح ← يمين غامق)
    grad = pygame.Surface((N, N))
    for x in range(N):
        u = x / N
        v = 1.0 - 0.62 * max(0.0, (u - 0.30)) / 0.70 - 0.16 * max(0.0, (0.30 - u)) / 0.30
        g = int(255 * max(0.3, v))
        pygame.draw.line(grad, (g, g, g), (x, 0), (x, N))
    surf.blit(grad, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    spec = pygame.Surface((N, N))
    spec.fill((0, 0, 0))
    k = int(N * 0.05)
    for i in range(k):
        a = int(34 * (1 - i / k))
        x = int(N * 0.34) + i - k // 2
        pygame.draw.line(spec, (a, a, a), (x, 0), (x, N))
    surf.blit(spec, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return pygame.transform.smoothscale(surf, (size, size))


# ---------- ملمس المربعات ----------
def make_tile(size, base, tex, seed):
    rnd = random.Random(seed)
    s = pygame.Surface((size, size))
    s.fill(base)
    if tex == "wood":
        for i in range(16):
            y = rnd.randint(0, size)
            col = shade(base, rnd.uniform(0.90, 1.07))
            pts = [(x, y + int(math.sin(x / size * 5 + i) * size * 0.015))
                   for x in range(0, size + 1, max(2, size // 8))]
            pygame.draw.lines(s, col, False, pts, rnd.choice((1, 1, 2)))
    else:
        for i in range(3):
            x, y = rnd.randint(0, size), rnd.randint(0, size)
            pts = []
            for j in range(9):
                x += rnd.randint(-size // 6, size // 6)
                y += rnd.randint(-size // 8, size // 5)
                pts.append((x, y))
            pygame.draw.lines(s, shade(base, rnd.uniform(0.86, 0.94)), False, pts, 1)
            pygame.draw.lines(s, shade(base, 1.06), False, [(a + 2, b + 1) for a, b in pts], 1)
    g = vgradient(size, size, (255, 255, 255), (222, 222, 222))
    s.blit(g, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    return s


def grid_pos(sq, flip):
    """المربع → (عمود، صف) على الشاشة."""
    r, c = sq >> 3, sq & 7
    return (7 - c, 7 - r) if flip else (c, r)


def screen_to_sq(col, row, flip):
    return ((7 - row) * 8 + (7 - col)) if flip else (row * 8 + col)


class Board2D:
    def __init__(self):
        self.key = None

    def setup(self, rect, theme, flip):
        x, y, w, h = rect
        S = min(w, h)
        self.S = S
        self.ox = x + (w - S) // 2
        self.oy = y + (h - S) // 2
        self.border = max(10, int(S * 0.05))
        self.sq = (S - 2 * self.border) // 8
        self.bx = self.ox + (S - self.sq * 8) // 2
        self.by = self.oy + (S - self.sq * 8) // 2
        key = (S, theme["name"], flip)
        if key == self.key:
            return
        self.key = key
        sq = self.sq
        # أبعاد القطع داخل المربع
        self.psize = int(sq * 0.96)
        self.sprites = {}
        for k in "pnbrqk":
            self.sprites[k.upper()] = make_piece_sprite(k, True, self.psize, theme)
            self.sprites[k] = make_piece_sprite(k, False, self.psize, theme)
        tl = [make_tile(sq, theme["light"], theme["tex"], 10 + i) for i in range(4)]
        td = [make_tile(sq, theme["dark"], theme["tex"], 50 + i) for i in range(4)]
        board = pygame.Surface((S, S), pygame.SRCALPHA)
        fr = vgradient(S, S, theme["frame2"], theme["frame"])
        board.blit(fr, (0, 0))
        rr = max(2, S // 60)
        pygame.draw.rect(board, theme["gold"], (rr, rr, S - 2 * rr, S - 2 * rr), max(1, S // 220))
        ix, iy = self.bx - self.ox, self.by - self.oy
        pygame.draw.rect(board, (0, 0, 0), (ix - 3, iy - 3, sq * 8 + 6, sq * 8 + 6))
        pygame.draw.rect(board, theme["gold"], (ix - 2, iy - 2, sq * 8 + 4, sq * 8 + 4), 2)
        for r in range(8):
            for c in range(8):
                light = (r + c) % 2 == 0
                tile = (tl if light else td)[(r * 3 + c * 5) % 4]
                board.blit(tile, (ix + c * sq, iy + r * sq))
        fs = max(12, int(self.border * 0.62))
        for i in range(8):
            fl = FILES[7 - i] if flip else FILES[i]
            rk = str(i + 1) if flip else str(8 - i)
            text(board, fl, fs, theme["gold"], (ix + i * sq + sq // 2, S - self.border // 2 - 1), shadow=False)
            text(board, fl, fs, theme["gold"], (ix + i * sq + sq // 2, self.border // 2 + 1), shadow=False)
            text(board, rk, fs, theme["gold"], (self.border // 2, iy + i * sq + sq // 2), shadow=False)
            text(board, rk, fs, theme["gold"], (S - self.border // 2, iy + i * sq + sq // 2), shadow=False)
        self.board_surf = board
        # طبقات التظليل
        def fillsq(col):
            s = pygame.Surface((sq, sq), pygame.SRCALPHA)
            s.fill(col)
            return s
        self.ov_last = fillsq((255, 214, 70, 96))
        self.ov_sel = fillsq((90, 220, 120, 130))
        self.ov_hint = fillsq((80, 150, 255, 130))
        self.dot = pygame.Surface((sq, sq), pygame.SRCALPHA)
        pygame.draw.circle(self.dot, (20, 70, 40, 170), (sq // 2, sq // 2), int(sq * 0.15))
        self.ring = pygame.Surface((sq, sq), pygame.SRCALPHA)
        pygame.draw.circle(self.ring, (200, 40, 40, 190), (sq // 2, sq // 2), int(sq * 0.47), max(3, sq // 11))
        self.glow = pygame.Surface((sq, sq), pygame.SRCALPHA)
        for i in range(10):
            pygame.draw.circle(self.glow, (230, 30, 30, 22 + i * 8), (sq // 2, sq // 2), int(sq * (0.62 - i * 0.05)))
        self.shadow = pygame.Surface((sq, sq), pygame.SRCALPHA)
        pygame.draw.ellipse(self.shadow, (0, 0, 0, 80), (int(sq * .17), int(sq * .76), int(sq * .66), int(sq * .15)))

    def sq_xy(self, sq, flip):
        c, r = grid_pos(sq, flip)
        return self.bx + c * self.sq, self.by + r * self.sq

    def pick(self, pos, flip):
        c = (pos[0] - self.bx) // self.sq
        r = (pos[1] - self.by) // self.sq
        if 0 <= c < 8 and 0 <= r < 8:
            return screen_to_sq(c, r, flip)
        return None

    def draw(self, surf, b, flip, view):
        surf.blit(self.board_surf, (self.ox, self.oy))
        sq = self.sq
        for s in view.get("last", ()):
            surf.blit(self.ov_last, self.sq_xy(s, flip))
        for s in view.get("hint", ()):
            surf.blit(self.ov_hint, self.sq_xy(s, flip))
        if view.get("sel") is not None:
            surf.blit(self.ov_sel, self.sq_xy(view["sel"], flip))
        if view.get("check") is not None:
            surf.blit(self.glow, self.sq_xy(view["check"], flip))
        hide = view.get("hide", ())
        for s in range(64):
            p = b[s]
            if p and s not in hide:
                x, y = self.sq_xy(s, flip)
                surf.blit(self.shadow, (x, y))
                surf.blit(self.sprites[p], (x + (sq - self.psize) // 2, y + (sq - self.psize) // 2 - int(sq * 0.02)))
        for to, cap in view.get("targets", ()):
            x, y = self.sq_xy(to, flip)
            surf.blit(self.ring if cap else self.dot, (x, y))
        for (p, s0, s1, t) in view.get("anim", ()):
            x0, y0 = self.sq_xy(s0, flip)
            x1, y1 = self.sq_xy(s1, flip)
            e = t * t * (3 - 2 * t)
            x = x0 + (x1 - x0) * e
            y = y0 + (y1 - y0) * e - math.sin(math.pi * e) * sq * 0.18
            surf.blit(self.shadow, (x0 + (x1 - x0) * e, y0 + (y1 - y0) * e))
            surf.blit(self.sprites[p], (int(x + (sq - self.psize) // 2), int(y + (sq - self.psize) // 2)))


# ============================================================
#         3D: قطع مخروطية (lathe) + لوحة بمنظور حقيقي
# ============================================================
def _chaikin(pts, it=1):
    for _ in range(it):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            out.append((a[0] * .75 + b[0] * .25, a[1] * .75 + b[1] * .25))
            out.append((a[0] * .25 + b[0] * .75, a[1] * .25 + b[1] * .75))
        out.append(pts[-1])
        pts = out
    return pts


def _sharp(*pts):
    """نقطة حادة: تكرارها يمنع التنعيم عندها."""
    return [p for p in pts for _ in (0, 1)]


# (نصف القطر، الارتفاع) من أسفل القاعدة إلى القمة
def _prof(kind):
    base = (_sharp((0.0, 0.0)) + _sharp((0.40, 0.0)) + _sharp((0.41, 0.07)) +
            [(0.36, 0.13), (0.30, 0.17)])
    if kind == "p":
        pts = base + [(0.19, 0.26), (0.13, 0.42), (0.12, 0.58)] + _sharp((0.24, 0.62)) + \
              _sharp((0.22, 0.67)) + [(0.12, 0.70), (0.19, 0.80), (0.23, 0.92), (0.19, 1.04),
                                      (0.10, 1.12), (0.0, 1.14)]
        return _chaikin(pts, 1)
    if kind == "r":
        pts = base + [(0.24, 0.26), (0.22, 0.60), (0.22, 0.92)] + _sharp((0.33, 0.97)) + \
              _sharp((0.33, 1.24)) + _sharp((0.27, 1.24)) + _sharp((0.27, 1.16)) + [(0.0, 1.16)]
        return _chaikin(pts, 1)
    if kind == "b":
        pts = base + [(0.20, 0.30), (0.12, 0.55), (0.11, 0.78)] + _sharp((0.25, 0.84)) + \
              _sharp((0.22, 0.90)) + [(0.13, 0.98), (0.21, 1.16), (0.22, 1.34), (0.17, 1.52),
                                      (0.08, 1.64), (0.10, 1.70), (0.07, 1.78), (0.0, 1.80)]
        return _chaikin(pts, 1)
    if kind == "q":
        pts = base + [(0.23, 0.32), (0.14, 0.62), (0.12, 0.90)] + _sharp((0.28, 0.98)) + \
              _sharp((0.24, 1.05)) + [(0.15, 1.15), (0.20, 1.40), (0.27, 1.62)] + \
              _sharp((0.30, 1.70)) + _sharp((0.22, 1.72)) + [(0.12, 1.74), (0.09, 1.84),
                                                          (0.11, 1.92), (0.07, 2.00), (0.0, 2.02)]
        return _chaikin(pts, 1)
    if kind == "k":
        pts = base + [(0.23, 0.32), (0.14, 0.62), (0.12, 0.90)] + _sharp((0.28, 0.98)) + \
              _sharp((0.24, 1.05)) + [(0.15, 1.15), (0.20, 1.42), (0.28, 1.62), (0.29, 1.76)] + \
              _sharp((0.31, 1.82)) + _sharp((0.17, 1.84)) + [(0.12, 1.88), (0.10, 1.95), (0.0, 1.97)]
        return _chaikin(pts, 1)
    # الحصان: قاعدة فقط
    pts = base + [(0.28, 0.24)] + _sharp((0.30, 0.30)) + [(0.0, 0.30)]
    return _chaikin(pts, 1)


PROFILES = {k: _prof(k) for k in "prbqkn"}
SEG = 22
PIECE_H = {"p": 1.14, "r": 1.24, "b": 1.80, "q": 2.02, "k": 2.30, "n": 1.50}

# مقطع رأس الحصان (جانبي) بإحداثيات 0..100، الأنف نحو اليسار
KNIGHT_HEAD = [(31, 64), (40, 55), (42, 48), (33, 46), (26, 50), (17, 48), (16, 42),
               (24, 32), (30, 26), (34, 13), (41, 20), (48, 11), (52, 22), (62, 28),
               (72, 42), (76, 58), (72, 70), (66, 78), (36, 78)]


def _norm(v):
    l = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return (v[0] / l, v[1] / l, v[2] / l)


LIGHT = _norm((-0.50, 0.80, 0.55))
HALF = _norm((LIGHT[0], LIGHT[1] + 0.0, LIGHT[2] + 1.0))


class PieceFactory:
    """يرسم صور القطع ثلاثية الأبعاد (sprites) حسب زاوية الكاميرا ويخزنها."""

    def __init__(self):
        self.cache = {}
        self.upu = 80          # بكسل لكل وحدة (قبل التكبير)
        self.theme = None

    def reset(self, theme, upu):
        self.cache = {}
        self.theme = theme
        self.upu = upu

    # --- بناء الوجوه: (العمق، لون، نقاط (sx,sy) بالوحدات) ---
    def _faces_lathe(self, kind, pitch, col, rot_y):
        sp, cp = math.sin(pitch), math.cos(pitch)
        prof = PROFILES[kind]
        rings = []
        ca = [math.cos(2 * math.pi * j / SEG + rot_y) for j in range(SEG)]
        sa = [math.sin(2 * math.pi * j / SEG + rot_y) for j in range(SEG)]
        for idx, (r, y) in enumerate(prof):
            ring = []
            for j in range(SEG):
                rr, yy = r, y
                if kind == "r" and y > 1.2 and r > 0.2 and j % 3 == 2:
                    yy -= 0.17
                if kind == "q" and 1.68 < y < 1.76 and r > 0.2:
                    rr = r * (1.28 if j % 2 == 0 else 0.92)
                    yy = y + (0.10 if j % 2 == 0 else 0.0)
                x, z = rr * ca[j], rr * sa[j]
                ring.append((x, yy, z))
            rings.append(ring)
        faces = []
        for i in range(len(prof) - 1):
            (r0, y0), (r1, y1) = prof[i], prof[i + 1]
            if abs(r1 - r0) < 1e-6 and abs(y1 - y0) < 1e-6:
                continue
            # عمودي على القطع في المستوى (r,y)
            nr, ny = (y1 - y0), -(r1 - r0)
            for j in range(SEG):
                j2 = (j + 1) % SEG
                ang = 2 * math.pi * (j + 0.5) / SEG + rot_y
                n = _norm((nr * math.cos(ang), ny, nr * math.sin(ang)))
                vis = n[1] * sp + n[2] * cp
                if vis <= -0.02:
                    continue
                quad = (rings[i][j], rings[i][j2], rings[i + 1][j2], rings[i + 1][j])
                faces.append(self._face(quad, n, col, sp, cp))
        return faces

    def _face(self, quad, n, col, sp, cp):
        pts = []
        dep = 0.0
        for (x, y, z) in quad:
            pts.append((x, y * cp - z * sp))
            dep += z * cp + y * sp
        d = max(0.0, n[0] * LIGHT[0] + n[1] * LIGHT[1] + n[2] * LIGHT[2])
        h = max(0.0, n[0] * HALF[0] + n[1] * HALF[1] + n[2] * HALF[2])
        spec = (h ** 28) * 0.55
        k = 0.30 + 0.78 * d
        c = (min(255, int(col[0] * k + 255 * spec)),
             min(255, int(col[1] * k + 255 * spec)),
             min(255, int(col[2] * k + 255 * spec)))
        return (dep / 4.0, c, pts)

    def _faces_knight(self, pitch, col, rot_y):
        sp, cp = math.sin(pitch), math.cos(pitch)
        sc = 0.0105
        T = 0.17
        pts2 = [((px - 50) * sc, (78 - py) * sc + 0.22) for (px, py) in KNIGHT_HEAD]
        cr, sr = math.cos(rot_y), math.sin(rot_y)

        def W(x, y, z):
            return (x * cr + z * sr, y, -x * sr + z * cr)

        faces = []
        n = len(pts2)
        # جوانب
        for i in range(n):
            (x0, y0), (x1, y1) = pts2[i], pts2[(i + 1) % n]
            nx, ny = (y1 - y0), -(x1 - x0)
            nn = _norm((nx, ny, 0.0))
            nw = W(nn[0], nn[1], nn[2])
            if nw[1] * sp + nw[2] * cp <= -0.02:
                continue
            quad = (W(x0, y0, -T), W(x1, y1, -T), W(x1, y1, T), W(x0, y0, T))
            faces.append(self._face(quad, nw, col, sp, cp))
        # الغطاءان
        for zs in (-T, T):
            nw = W(0, 0, 1 if zs > 0 else -1)
            if nw[1] * sp + nw[2] * cp <= 0:
                continue
            quad = [W(x, y, zs) for (x, y) in pts2]
            f = self._face(quad[:4], nw, col, sp, cp)
            pts = []
            dep = 0
            for q in quad:
                pts.append((q[0], q[1] * cp - q[2] * sp))
                dep += q[2] * cp + q[1] * sp
            faces.append((dep / len(quad) + 5.0, f[1], pts))   # الغطاء فوق الجوانب
        # عين
        return faces

    def _faces_cross(self, pitch, col):
        sp, cp = math.sin(pitch), math.cos(pitch)
        faces = []

        def box(cx, cy, hx, hy, hz):
            xs = (cx - hx, cx + hx)
            ys = (cy - hy, cy + hy)
            zs = (-hz, hz)
            defs = [((0, 0, 1), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
                    ((0, 1, 0), [(0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)]),
                    ((1, 0, 0), [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]),
                    ((-1, 0, 0), [(0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)])]
            for n, idx in defs:
                if n[1] * sp + n[2] * cp <= 0 and n[0] == 0:
                    continue
                quad = [(xs[a], ys[b], zs[c]) for a, b, c in idx]
                faces.append(self._face(quad, n, col, sp, cp))
        box(0, 2.14, 0.04, 0.16, 0.04)
        box(0, 2.18, 0.12, 0.04, 0.04)
        return faces

    def sprite(self, kind, white, pitch_q, rot_q):
        """يعيد (Surface، إزاحة ظهر القاعدة x، y) بالبكسل."""
        key = (kind, white, pitch_q, rot_q)
        hit = self.cache.get(key)
        if hit:
            return hit
        if len(self.cache) > 900:
            self.cache = {}
        th = self.theme
        pitch = math.radians(pitch_q)
        rot = math.radians(rot_q)
        col = th["wp"] if white else th["bp"]
        if white:
            col = mix(col, (255, 255, 255), 0.08)
        else:
            col = shade(col, 1.25)
        lat = "n" if kind == "n" else kind
        faces = self._faces_lathe(lat, pitch, col, 0.0 if kind != "n" else 0.0)
        if kind == "n":
            faces += self._faces_knight(pitch, col, rot)
            order_base = len(faces)
        if kind == "k":
            faces += self._faces_cross(pitch, th["gold"])
        faces.sort(key=lambda f: f[0])
        SS = 2
        u = self.upu * SS
        xs = [p[0] for f in faces for p in f[2]]
        ys = [p[1] for f in faces for p in f[2]]
        pad = 3
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        w = int((x1 - x0) * u) + 2 * pad
        h = int((y1 - y0) * u) + 2 * pad
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        for dep, c, pts in faces:
            P = [(int((p[0] - x0) * u) + pad, int((y1 - p[1]) * u) + pad) for p in pts]
            pygame.draw.polygon(surf, c, P)
            pygame.draw.polygon(surf, c, P, 1)     # يخفي الفواصل بين الوجوه
        small = pygame.transform.smoothscale(surf, (max(2, w // SS), max(2, h // SS)))
        ax = int((0 - x0) * self.upu) + pad // SS      # موضع مركز القاعدة (y=0,z=0)
        ay = int((y1 - 0.0) * self.upu) + pad // SS
        res = (small, ax, ay)
        self.cache[key] = res
        return res


class Board3D:
    def __init__(self):
        self.yaw = 0.0           # بالدرجات
        self.pitch = 52.0
        self.zoom = 1.0
        self.pf = PieceFactory()
        self.key = None
        self.flip = False
        self.shadow_img = None

    # ---------- الكاميرا ----------
    def setup(self, rect, theme, flip):
        x, y, w, h = rect
        self.rect = rect
        self.theme = theme
        self.cx = x + w / 2.0
        self.cy = y + h / 2.0
        self.W, self.H = w, h
        self.dist = 14.0
        # البعد البؤري: اللوحة (9.4 وحدة) تملأ العرض/الارتفاع
        self.F = min(w / 11.0, h / 9.6) * self.dist * self.zoom
        key = (w, h, theme["name"], round(self.zoom, 2))
        self.flip = flip
        if key != self.key:
            self.key = key
            upu = int(self.F / self.dist * 1.1)
            self.pf.reset(theme, max(30, upu))
            self._build_static()

    def _build_static(self):
        s = pygame.Surface((24, 24), pygame.SRCALPHA)
        for i in range(12):
            pygame.draw.circle(s, (0, 0, 0, 14), (12, 12), 12 - i)
        self.shadow_img = s

    def _cam(self):
        psi = math.radians(self.yaw + (180.0 if self.flip else 0.0))
        phi = math.radians(self.pitch)
        cphi, sphi = math.cos(phi), math.sin(phi)
        C = (self.dist * cphi * math.sin(psi), self.dist * sphi, self.dist * cphi * math.cos(psi))
        f = (-C[0] / self.dist, -C[1] / self.dist, -C[2] / self.dist)
        right = (math.cos(psi), 0.0, -math.sin(psi))
        zc = (-f[0], -f[1], -f[2])
        yc = (zc[1] * right[2] - zc[2] * right[1], zc[2] * right[0] - zc[0] * right[2],
              zc[0] * right[1] - zc[1] * right[0])
        return C, f, right, yc

    def prepare(self):
        self.cam = self._cam()
        self.psi = math.radians(self.yaw + (180.0 if self.flip else 0.0))

    def proj(self, x, y, z):
        C, f, r, u = self.cam
        dx, dy, dz = x - C[0], y - C[1], z - C[2]
        d = dx * f[0] + dy * f[1] + dz * f[2]
        if d < 0.3:
            d = 0.3
        k = self.F / d
        return (self.cx + (dx * r[0] + dy * r[1] + dz * r[2]) * k,
                self.cy - (dx * u[0] + dy * u[1] + dz * u[2]) * k, d)

    def unproject(self, px, py):
        """نقطة الشاشة → إحداثيات (x,z) على سطح اللوحة (y=0)."""
        C, f, r, u = self.cam
        sx = (px - self.cx) / self.F
        sy = -(py - self.cy) / self.F
        d = (f[0] + sx * r[0] + sy * u[0], f[1] + sx * r[1] + sy * u[1], f[2] + sx * r[2] + sy * u[2])
        if abs(d[1]) < 1e-6:
            return None
        t = -C[1] / d[1]
        if t <= 0:
            return None
        return C[0] + d[0] * t, C[2] + d[2] * t

    # ---------- نظام الإحداثيات ----------
    @staticmethod
    def sq_to_xz(sq):
        return (sq & 7) - 3.5, (sq >> 3) - 3.5

    @staticmethod
    def xz_to_sq(x, z):
        c = int(math.floor(x + 4.0))
        r = int(math.floor(z + 4.0))
        if 0 <= c < 8 and 0 <= r < 8:
            return r * 8 + c
        return None

    def pick(self, pos):
        p = self.unproject(pos[0], pos[1])
        if not p:
            return None
        return self.xz_to_sq(p[0], p[1])

    def _quad(self, x0, z0, x1, z1, y=0.0):
        return [self.proj(x0, y, z0)[:2], self.proj(x1, y, z0)[:2],
                self.proj(x1, y, z1)[:2], self.proj(x0, y, z1)[:2]]

    def _ellipse(self, x, z, rad, n=18, y=0.0):
        return [self.proj(x + rad * math.cos(2 * math.pi * i / n), y,
                          z + rad * math.sin(2 * math.pi * i / n))[:2] for i in range(n)]

    # ---------- الرسم ----------
    def draw(self, surf, b, view, now):
        th = self.theme
        self.prepare()
        # ظل اللوحة على الأرض
        sh = self._ellipse(0, 0, 7.2, 36, -0.55)
        gl = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(gl, (0, 0, 0, 90), sh)
        surf.blit(gl, (0, 0))
        T = 0.55                      # سُمك اللوحة
        edge = 4.55                   # نصف عرض الإطار الخارجي
        # جوانب الإطار (الوجوه المرئية فقط)
        C = self.cam[0]
        corners = [(-edge, -edge), (edge, -edge), (edge, edge), (-edge, edge)]
        for i in range(4):
            a, c = corners[i], corners[(i + 1) % 4]
            mx, mz = (a[0] + c[0]) / 2.0, (a[1] + c[1]) / 2.0
            nx, nz = (mx, mz)
            nn = math.sqrt(nx * nx + nz * nz)
            if (C[0] * nx / nn + C[2] * nz / nn) > edge * 0.7:
                q = [self.proj(a[0], 0, a[1])[:2], self.proj(c[0], 0, c[1])[:2],
                     self.proj(c[0], -T, c[1])[:2], self.proj(a[0], -T, a[1])[:2]]
                shd = 0.55 + 0.25 * abs(nx / nn if i % 2 else nz / nn)
                pygame.draw.polygon(surf, shade(th["frame"], shd), q)
                pygame.draw.polygon(surf, shade(th["gold"], 0.7), q, 2)
        # سطح الإطار
        pygame.draw.polygon(surf, th["frame2"], self._quad(-edge, -edge, edge, edge))
        pygame.draw.polygon(surf, shade(th["frame"], 0.8), self._quad(-4.12, -4.12, 4.12, 4.12))
        pygame.draw.polygon(surf, th["gold"], self._quad(-4.06, -4.06, 4.06, 4.06), 2)
        pygame.draw.polygon(surf, th["gold"], self._quad(-edge + 0.07, -edge + 0.07, edge - 0.07, edge - 0.07), 2)
        # المربعات
        for sq in range(64):
            c, r = sq & 7, sq >> 3
            light = (c + r) % 2 == 0
            col = th["light"] if light else th["dark"]
            x, z = c - 4.0, r - 4.0
            pygame.draw.polygon(surf, col, self._quad(x, z, x + 1, z + 1))
        # تظليل الألوان بعمق خفيف (لمعان)
        # إشارات الإحداثيات
        for i in range(8):
            xs, zs = i - 3.5, 4.33
            fl = FILES[i]
            rk = str(8 - i)
            for (px, pz, t) in ((xs, zs, fl), (xs, -zs, fl), (-zs, xs, rk), (zs, xs, rk)):
                p = self.proj(px, 0, pz)
                text(surf, t, int(self.F / self.dist * 0.34), th["gold"], (p[0], p[1]), shadow=False)
        # إبراز المربعات
        def hl(sq, col, scale=1.0):
            x, z = self.sq_to_xz(sq)
            h = 0.5 * scale
            ov = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            pygame.draw.polygon(ov, col, self._quad(x - h, z - h, x + h, z + h))
            surf.blit(ov, (0, 0))
        for s in view.get("last", ()):
            hl(s, (255, 214, 70, 100))
        for s in view.get("hint", ()):
            hl(s, (80, 150, 255, 130))
        if view.get("sel") is not None:
            hl(view["sel"], (90, 230, 120, 140))
        for to, cap in view.get("targets", ()):
            x, z = self.sq_to_xz(to)
            ov = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            if cap:
                pygame.draw.polygon(ov, (220, 40, 40, 150), self._ellipse(x, z, 0.46, 20))
                pygame.draw.polygon(ov, (0, 0, 0, 0), self._ellipse(x, z, 0.30, 20))
                pygame.draw.polygon(ov, (255, 120, 120, 210), self._ellipse(x, z, 0.46, 20), 3)
            else:
                pygame.draw.polygon(ov, (30, 90, 60, 190), self._ellipse(x, z, 0.17, 14))
            surf.blit(ov, (0, 0))
        if view.get("check") is not None:
            hl(view["check"], (230, 30, 30, 120))
        # --- القطع مرتبة من الأبعد إلى الأقرب ---
        hide = view.get("hide", ())
        items = []
        for s in range(64):
            p = b[s]
            if p and s not in hide:
                x, z = self.sq_to_xz(s)
                items.append((p, x, 0.0, z, 0.0))
        for (p, s0, s1, t) in view.get("anim", ()):
            x0, z0 = self.sq_to_xz(s0)
            x1, z1 = self.sq_to_xz(s1)
            e = t * t * (3 - 2 * t)
            items.append((p, x0 + (x1 - x0) * e, math.sin(math.pi * e) * 1.1, z0 + (z1 - z0) * e, e))
        out = []
        for (p, x, y, z, e) in items:
            pr = self.proj(x, 0, z)
            out.append((pr[2], p, x, y, z))
        out.sort(key=lambda t: -t[0])
        phi_q = int(round(self.pitch / 4.0) * 4)
        scale = self.F / self.dist
        for (d, p, x, y, z) in out:
            white = p in WSET
            k = KIND[p]
            # ظل
            pr0 = self.proj(x, 0, z)
            sw = max(6, int(self.F / pr0[2] * 1.05))
            shs = pygame.transform.smoothscale(self.shadow_img, (sw, max(3, int(sw * math.sin(math.radians(self.pitch)) * 0.85))))
            surf.blit(shs, (pr0[0] - shs.get_width() // 2, pr0[1] - shs.get_height() // 2))
            # زاوية دوران الحصان بالنسبة للكاميرا
            rot_q = 0
            if k == "n":
                base = -50.0 if white else 130.0
                if self.flip:
                    base += 0.0
                rot_q = int(round(((base - math.degrees(self.psi)) % 360.0) / 10.0) * 10) % 360
            spr, ax, ay = self.pf.sprite(k, white, phi_q, rot_q)
            pr = self.proj(x, y, z)
            ratio = (self.F / pr[2]) / self.pf.upu
            # قاعدة القطعة عند ارتفاع y فوق اللوحة
            if abs(ratio - 1.0) > 0.015:
                nw = max(4, int(spr.get_width() * ratio))
                nh = max(4, int(spr.get_height() * ratio))
                img = pygame.transform.smoothscale(spr, (nw, nh))
                ax2, ay2 = ax * ratio, ay * ratio
            else:
                img, ax2, ay2 = spr, ax, ay
            surf.blit(img, (int(pr[0] - ax2), int(pr[1] - ay2)))


# ============================================================
#                         التطبيق (الواجهة)
# ============================================================
GOLD = (232, 196, 108)
INK = (16, 12, 10)


def rrect(surf, color, rect, rad, width=0):
    try:
        pygame.draw.rect(surf, color, rect, width, border_radius=rad)
    except TypeError:
        pygame.draw.rect(surf, color, rect, width)


def draw_button(surf, rect, label, theme, active=False, hot=False, small=False, icon=None):
    x, y, w, h = rect
    rad = max(6, h // 4)
    base = theme["frame2"]
    top = mix(base, (255, 255, 255), 0.16 if not active else 0.0)
    bot = shade(base, 0.55 if not active else 0.75)
    if active:
        top, bot = mix(theme["gold"], (255, 255, 255), 0.25), shade(theme["gold"], 0.72)
    g = vgradient(w, h, top, bot)
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    rrect(mask, (255, 255, 255, 255), (0, 0, w, h), rad)
    g = g.convert_alpha() if hasattr(g, "convert_alpha") else g
    g.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    surf.blit(g, (x, y))
    rrect(surf, theme["gold"] if not hot else (255, 255, 255), (x, y, w, h), rad, 2)
    col = INK if active else (246, 238, 220)
    if icon:
        icon(surf, (x + w // 2, y + h // 2), h * 0.28, col)
    else:
        text(surf, label, int(h * (0.42 if not small else 0.36)), col, (x + w // 2, y + h // 2),
             shadow=not active)


def icon_arrow(direction):
    def f(surf, c, r, col):
        x, y = c
        if direction == "L":
            pts = [(x + r, y - r), (x - r, y), (x + r, y + r)]
        elif direction == "R":
            pts = [(x - r, y - r), (x + r, y), (x - r, y + r)]
        elif direction == "U":
            pts = [(x - r, y + r), (x, y - r), (x + r, y + r)]
        else:
            pts = [(x - r, y - r), (x, y + r), (x + r, y - r)]
        pygame.draw.polygon(surf, col, pts)
    return f


def icon_plus(sign):
    def f(surf, c, r, col):
        x, y = c
        t = max(2, int(r * 0.38))
        pygame.draw.line(surf, col, (x - r, y), (x + r, y), t)
        if sign > 0:
            pygame.draw.line(surf, col, (x, y - r), (x, y + r), t)
    return f


class Button:
    def __init__(self, key, rect, label="", icon=None, active=False):
        self.key, self.rect, self.label, self.icon, self.active = key, rect, label, icon, active

    def hit(self, p):
        x, y, w, h = self.rect
        return x <= p[0] < x + w and y <= p[1] < y + h


class App:
    def __init__(self):
        pygame.init()
        size = (0, 0)
        env = os.environ.get("CHESS_SIZE")
        if env:
            size = tuple(int(v) for v in env.split("x"))
        self.screen = pygame.display.set_mode(size)
        pygame.display.set_caption("Royal Chess")
        self.clock = pygame.time.Clock()
        # الإعدادات
        self.mode = "ai"          # ai | two
        self.color = 0            # 0 أبيض، 1 أسود، 2 عشوائي
        self.level = 1
        self.view = "2d"
        self.theme_i = 0
        self.screen_state = "menu"
        self.game = Game()
        self.started = False
        self.human = 0
        self.flip = False
        self.b2 = Board2D()
        self.b3 = Board3D()
        self.icons = {}
        self.icon_key = None
        self.bg_cache = None
        self.sel = None
        self.targets = []
        self.last = ()
        self.anim = None
        self.ai_th = None
        self.ai_token = 0
        self.ai_started = 0.0
        self.hint_th = None
        self.hint = ()
        self.promo = None
        self.down = None
        self.moved = False
        self.drag = None
        self.over_dismissed = False
        self.buttons = []
        self.menu_buttons = []
        self.particles = []
        self.toast = ("", 0.0)
        self.t_start = time.time()

    # ---------- مساعدات ----------
    @property
    def theme(self):
        return THEMES[self.theme_i]

    def human_turn(self):
        g = self.game
        if g.result or self.anim:
            return False
        return self.mode == "two" or g.pos.turn == self.human

    def new_game(self):
        self.game = Game()
        self.started = True
        self.human = random.randint(0, 1) if self.color == 2 else self.color
        self.flip = (self.mode == "ai" and self.human == 1)
        self.b3.flip = self.flip
        self.sel, self.targets, self.last, self.hint = None, [], (), ()
        self.anim = None
        self.ai_th = None
        self.ai_token += 1
        self.promo = None
        self.over_dismissed = False
        self.particles = []
        self.screen_state = "play"

    def say(self, s):
        self.toast = (s, time.time() + 2.2)

    # ---------- الحركة ----------
    def play_move(self, m):
        g = self.game
        b = g.pos.b
        piece = b[m[0]]
        cap = g.push(m)
        u = g.hist[-1][1]
        rook = None
        frm, to, _ = m
        if KIND[piece] == "k" and abs(to - frm) == 2:
            rf, rt = (frm + 3, frm + 1) if to > frm else (frm - 4, frm - 1)
            rook = (g.pos.b[rt], rf, rt)
        ghost = []
        if u[2]:
            ghost.append((to, u[2]))
        if u[7]:
            ghost.append((u[7][0], u[7][1]))
        self.anim = dict(piece=g.pos.b[to], frm=frm, to=to, rook=rook, ghost=ghost,
                         t0=time.time(), dur=0.30 if not cap else 0.34)
        self.last = (frm, to)
        self.sel, self.targets, self.hint = None, [], ()
        self.hint_th = None
        if g.result:
            self.over_dismissed = False
            self._confetti(g.result[0])

    def _confetti(self, res):
        self.particles = []
        if "wins" in res:
            for i in range(90):
                self.particles.append([random.random(), -random.random() * 0.6,
                                       random.uniform(-0.05, 0.05), random.uniform(0.15, 0.5),
                                       random.choice([(255, 215, 90), (255, 255, 255), (255, 140, 60), (120, 220, 255)]),
                                       random.uniform(2, 6)])

    def try_click(self, sq):
        g = self.game
        if not self.human_turn() or self.promo:
            return
        p = g.pos.b[sq]
        mine = p and ((p in WSET) == (g.pos.turn == 0))
        if self.sel is not None and sq != self.sel:
            ms = [m for m in g.moves_from(self.sel) if m[1] == sq]
            if ms:
                if len(ms) > 1:
                    self.promo = ms
                else:
                    self.play_move(ms[0])
                return
        if mine:
            self.sel = sq
            self.targets = []
            for m in g.moves_from(sq):
                cap = bool(g.pos.b[m[1]]) or (KIND[p] == "p" and (m[0] & 7) != (m[1] & 7))
                if (m[1], cap) not in self.targets:
                    self.targets.append((m[1], cap))
        else:
            self.sel, self.targets = None, []

    def undo(self):
        g = self.game
        if not g.hist:
            return
        self.ai_token += 1
        self.ai_th = None
        self.anim = None
        n = 1
        if self.mode == "ai":
            n = 2 if len(g.hist) >= 2 and g.pos.turn == self.human else 1
            if g.pos.turn != self.human:
                n = 1
        for _ in range(n):
            g.pop()
        self.sel, self.targets, self.hint = None, [], ()
        self.last = (g.hist[-1][0][0], g.hist[-1][0][1]) if g.hist else ()
        self.over_dismissed = True
        self.promo = None

    def ask_hint(self):
        if self.game.result or self.hint_th or not self.human_turn():
            return
        self.hint_th = AIThread(self.game.pos, 2)
        self.hint_th.start()
        self.say("Thinking of a hint...")

    # ---------- التحديث ----------
    def update(self):
        now = time.time()
        a = self.anim
        if a and now - a["t0"] >= a["dur"]:
            self.anim = None
        g = self.game
        if self.hint_th and self.hint_th.done:
            m = self.hint_th.result
            self.hint_th = None
            if m and not g.result:
                self.hint = (m[0], m[1])
        if (self.screen_state == "play" and self.mode == "ai" and not g.result and not self.anim
                and g.pos.turn != self.human):
            if self.ai_th is None:
                self.ai_th = AIThread(g.pos, self.level)
                self.ai_th.token = self.ai_token
                self.ai_th.start()
                self.ai_started = now
            elif self.ai_th.done and now - self.ai_started > 0.45:
                th = self.ai_th
                self.ai_th = None
                if th.token == self.ai_token and th.result in g.legal():
                    self.play_move(th.result)
        for p in self.particles:
            p[1] += p[3] * 0.016 * 2
            p[0] += p[2] * 0.016 * 2
        self.particles = [p for p in self.particles if p[1] < 1.1]

    # ---------- التخطيط ----------
    def layout(self):
        W, H = self.screen.get_size()
        self.W, self.H = W, H
        portrait = H >= W * 1.05
        self.portrait = portrait
        L = {}
        if portrait:
            hdr = int(H * 0.07)
            strip = int(H * 0.042)
            info = int(H * 0.034)
            bh = int(min(H * 0.062, W * 0.13))
            gap = int(W * 0.02)
            panel = 2 * bh + 3 * gap
            L["hdr"] = (0, 0, W, hdr)
            L["top"] = (0, hdr, W, strip)
            by = hdr + strip
            bhh = H - by - strip - info - panel
            L["board"] = (0, by, W, bhh)
            L["bot"] = (0, by + bhh, W, strip)
            L["info"] = (0, by + bhh + strip, W, info)
            if self.view == "2d":
                S = min(W, bhh)
                by2 = by + (bhh - S) // 2
                L["top"] = (0, by2 - strip, W, strip)
                L["bot"] = (0, by2 + S, W, strip)
            py = H - panel
            cols, rows = 3, 2
            bw = (W - gap * (cols + 1)) // cols
            L["btn"] = [(gap + c * (bw + gap), py + gap + r * (bh + gap), bw, bh)
                        for r in range(rows) for c in range(cols)]
        else:
            pw = max(int(W * 0.30), 260)
            bw_ = W - pw
            L["board"] = (0, 0, bw_, H)
            gap = int(H * 0.02)
            hdr = int(H * 0.11)
            L["hdr"] = (bw_, 0, pw, hdr)
            strip = int(H * 0.075)
            L["top"] = (bw_, hdr, pw, strip)
            L["bot"] = (bw_, hdr + strip + int(H * 0.12), pw, strip)
            L["info"] = (bw_, hdr + strip, pw, int(H * 0.12))
            bh = int(H * 0.085)
            cols = 2
            bw = (pw - gap * 3) // 2
            y0 = H - (3 * bh + 4 * gap)
            L["btn"] = [(bw_ + gap + c * (bw + gap), y0 + gap + r * (bh + gap), bw, bh)
                        for r in range(3) for c in range(cols)]
        self.L = L

    def make_buttons(self):
        r = self.L["btn"]
        labels = [("view", "3D" if self.view == "2d" else "2D"), ("undo", "Undo"), ("hint", "Hint"),
                  ("flip", "Flip"), ("new", "New"), ("menu", "Menu")]
        self.buttons = [Button(k, r[i], l) for i, (k, l) in enumerate(labels)]
        if self.view == "3d":
            bx, by, bw, bh = self.L["board"]
            s = int(min(bw, bh) * 0.115)
            m = int(s * 0.18)
            specs = [("rotL", icon_arrow("L")), ("rotR", icon_arrow("R")), ("tiltU", icon_arrow("U")),
                     ("tiltD", icon_arrow("D")), ("zoomI", icon_plus(1)), ("zoomO", icon_plus(-1))]
            for i, (k, ic) in enumerate(specs):
                x = bx + m + i * (s + m)
                self.buttons.append(Button(k, (x, by + bh - s - m, s, s), "", ic))

    # ---------- الأيقونات الصغيرة (المأخوذة) ----------
    def get_icon(self, p, size):
        key = (self.theme_i, size)
        if self.icon_key != key:
            self.icon_key = key
            self.icons = {}
        if p not in self.icons:
            self.icons[p] = make_piece_sprite(KIND[p], p in WSET, size, self.theme)
        return self.icons[p]

    # ---------- الخلفية ----------
    def bg(self):
        key = (self.W, self.H, self.theme_i)
        if not self.bg_cache or self.bg_cache[0] != key:
            th = self.theme
            s = vgradient(self.W, self.H, th["bg1"], th["bg2"])
            glow = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            cx, cy = self.W // 2, int(self.H * 0.42)
            R = int(max(self.W, self.H) * 0.62)
            for i in range(14):
                a = 8 + i * 2
                pygame.draw.circle(glow, th["frame2"] + (a,), (cx, cy), int(R * (1 - i / 14.0)))
            s.blit(glow, (0, 0))
            self.bg_cache = (key, s)
        return self.bg_cache[1]

    # ---------- الرسم: اللعب ----------
    def draw_play(self):
        scr = self.screen
        th = self.theme
        L = self.L
        g = self.game
        scr.blit(self.bg(), (0, 0))
        # الترويسة
        hx, hy, hw, hh = L["hdr"]
        text(scr, "ROYAL CHESS", int(hh * (0.56 if self.portrait else 0.34)), th["gold"],
             (hx + hw // 2, hy + hh // 2 - (0 if self.portrait else 6)))
        # شرائط المأخوذات
        wcap, bcap = g.captured()
        mat = g.material()
        top_is_black = not self.flip
        for name, items, rect, adv in (("top", bcap if top_is_black else wcap, L["top"], None),
                                       ("bot", wcap if top_is_black else bcap, L["bot"], None)):
            x, y, w, h = rect
            sz = int(h * 0.92)
            xx = x + int(w * 0.03)
            yy = y + (h - sz) // 2
            step = max(6, int(sz * 0.42))
            for p in items:
                scr.blit(self.get_icon(p, sz), (xx, yy))
                xx += step
            # فرق المادة لصاحب التفوق
            owner_white = (name == "bot") == top_is_black
            if (mat > 0 and owner_white) or (mat < 0 and not owner_white):
                text(scr, "+%d" % abs(mat), int(h * 0.62), th["gold"], (x + w - int(w * 0.04), y + h // 2),
                     anchor="midright")
        # اللوحة
        view = self.view_state()
        bd = self.draw_board_list()
        if self.view == "2d":
            self.b2.setup(L["board"], th, self.flip)
            if self.drag:
                bd[self.drag[0]] = 0
            self.b2.draw(scr, bd, self.flip, view)
            if self.drag:
                sp = self.b2.sprites[self.drag[1]]
                mx, my = self.drag[2]
                scr.blit(sp, (mx - sp.get_width() // 2, my - int(sp.get_height() * 0.78)))
        else:
            self.b3.setup(L["board"], th, self.flip)
            clip = scr.get_clip()
            scr.set_clip(pygame.Rect(L["board"]))
            self.b3.draw(scr, bd, view, time.time())
            scr.set_clip(clip)
        # سطر المعلومات
        ix, iy, iw, ih = L["info"]
        self.draw_info(ix, iy, iw, ih)
        # الأزرار
        for bt in self.buttons:
            draw_button(scr, bt.rect, bt.label, th, active=(bt.key == "hint" and self.hint_th is not None),
                        small=not self.portrait, icon=bt.icon)
        # حالة اللعبة
        self.draw_status()
        # تنبيه
        if self.toast[1] > time.time():
            r = Fonts.get(int(self.H * 0.03)).render(self.toast[0], True, INK)
            w, h = r.get_width() + 30, r.get_height() + 14
            bx, by, bw, bh = L["board"]
            tx, ty = bx + (bw - w) // 2, by + int(bh * 0.04)
            rrect(scr, GOLD, (tx, ty, w, h), h // 2)
            scr.blit(r, (tx + 15, ty + 7))
        if self.promo:
            self.draw_promo()
        elif g.result and not self.over_dismissed and not self.anim:
            self.draw_over()
        for p in self.particles:
            pygame.draw.circle(scr, p[4], (int(p[0] * self.W), int(p[1] * self.H)), int(p[5]))

    def view_state(self):
        g = self.game
        v = {"last": self.last, "hint": self.hint, "sel": self.sel, "targets": self.targets}
        if g.in_check() and not g.result or (g.result and g.result[1] == "Checkmate"):
            v["check"] = g.pos.ksq[g.pos.turn]
        a = self.anim
        if a:
            t = (time.time() - a["t0"]) / a["dur"]
            t = max(0.0, min(1.0, t))
            lst = [(a["piece"], a["frm"], a["to"], t)]
            if a["rook"]:
                lst.append((a["rook"][0], a["rook"][1], a["rook"][2], t))
            v["anim"] = lst
        return v

    def draw_board_list(self):
        bd = self.game.pos.b[:]
        a = self.anim
        if a:
            bd[a["to"]] = 0
            if a["rook"]:
                bd[a["rook"][2]] = 0
            for sq, p in a["ghost"]:
                bd[sq] = p
        return bd

    def draw_info(self, x, y, w, h):
        g = self.game
        scr = self.screen
        th = self.theme
        mv = [h_[2] for h_ in g.hist]
        if not mv:
            return
        n = len(mv)
        start = max(0, n - 6)
        if start % 2:
            start -= 1
        parts = []
        for i in range(max(0, start), n):
            if i % 2 == 0:
                parts.append("%d. %s" % (i // 2 + 1, mv[i]))
            else:
                parts.append(mv[i])
        s = "  ".join(parts)
        if self.portrait:
            text(scr, s, int(h * 0.82), (210, 200, 180), (x + w // 2, y + h // 2), shadow=False)
        else:
            lines = []
            cur = ""
            for ptxt in parts:
                if len(cur) + len(ptxt) > 20:
                    lines.append(cur)
                    cur = ""
                cur += ptxt + "  "
            lines.append(cur)
            for i, ln in enumerate(lines[-4:]):
                text(scr, ln, int(self.H * 0.034), (210, 200, 180), (x + 12, y + 10 + i * int(self.H * 0.04)),
                     anchor="topleft", shadow=False)

    def draw_status(self):
        g = self.game
        th = self.theme
        x, y, w, h = self.L["hdr"]
        if g.result:
            s = g.result[0] + " - " + g.result[1]
            col = GOLD
        elif self.ai_th is not None and self.mode == "ai":
            s = "Computer is thinking" + "." * (int(time.time() * 3) % 4)
            col = (200, 220, 255)
        else:
            s = ("White" if g.pos.turn == 0 else "Black") + " to move"
            if g.in_check():
                s += "  -  CHECK!"
            col = (240, 120, 100) if g.in_check() else (236, 230, 214)
        if self.portrait:
            text(self.screen, s, int(h * 0.30), col, (x + w // 2, y + int(h * 0.86)), shadow=True)
        else:
            text(self.screen, s, int(h * 0.19), col, (x + w // 2, y + int(h * 0.80)), shadow=True)

    def draw_promo(self):
        scr = self.screen
        th = self.theme
        ov = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 170))
        scr.blit(ov, (0, 0))
        w = int(min(self.W * 0.92, self.H * 0.9))
        sz = w // 4
        x0 = (self.W - w) // 2
        y0 = self.H // 2 - sz // 2
        rrect(scr, th["frame"], (x0 - 10, y0 - sz // 2 - 14, w + 20, sz * 2 + 20), 22)
        rrect(scr, th["gold"], (x0 - 10, y0 - sz // 2 - 14, w + 20, sz * 2 + 20), 22, 3)
        text(scr, "Promote to", int(sz * 0.32), th["gold"], (self.W // 2, y0 - sz // 4))
        white = self.game.pos.turn == 0
        self.promo_rects = []
        for i, k in enumerate("qrbn"):
            r = (x0 + i * sz + 4, y0 + 4, sz - 8, sz - 8)
            rrect(scr, mix(th["light"], th["dark"], 0.3 + 0.4 * (i % 2)), r, 14)
            sp = self.get_icon(k.upper() if white else k, sz - 12)
            scr.blit(sp, (r[0] + 2, r[1] + 2))
            self.promo_rects.append((r, k))

    def draw_over(self):
        scr = self.screen
        th = self.theme
        g = self.game
        ov = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 150))
        scr.blit(ov, (0, 0))
        w, h = int(self.W * 0.86), int(min(self.H * 0.34, self.W * 0.8))
        x, y = (self.W - w) // 2, (self.H - h) // 2
        rrect(scr, th["frame"], (x, y, w, h), 26)
        rrect(scr, th["gold"], (x, y, w, h), 26, 4)
        rrect(scr, th["gold"], (x + 10, y + 10, w - 20, h - 20), 20, 1)
        res, why = g.result
        text(scr, res.upper() if "wins" in res else res, int(h * 0.20), th["gold"], (x + w // 2, y + int(h * 0.22)))
        text(scr, why, int(h * 0.12), (230, 222, 204), (x + w // 2, y + int(h * 0.40)))
        bw = int(w * 0.40)
        bh = int(h * 0.20)
        self.over_btns = [("again", (x + int(w * 0.07), y + int(h * 0.60), bw, bh), "Play again"),
                          ("close", (x + w - int(w * 0.07) - bw, y + int(h * 0.60), bw, bh), "View board")]
        for k, r, l in self.over_btns:
            draw_button(scr, r, l, th, active=(k == "again"))

    # ---------- القائمة ----------
    def build_menu(self):
        W, H = self.W, self.H
        th = self.theme
        rows = [("Game", "mode", [("ai", "Vs Computer"), ("two", "Two Players")]),
                ("Play as", "color", [(0, "White"), (1, "Black"), (2, "Random")]),
                ("Level", "level", [(0, "Easy"), (1, "Normal"), (2, "Hard"), (3, "Master")]),
                ("View", "view", [("2d", "2D Classic"), ("3d", "3D")]),
                ("Theme", "theme_i", [(0, "Wood"), (1, "Marble"), (2, "Royal")])]
        self.menu_rows = []
        n = len(rows) + 3
        unit = min(H / (n + 2.4), W * 0.2)
        y = unit * 2.45 if H > W else unit * 1.5
        rh = unit * 0.62
        self.menu_buttons = []
        for title, attr, opts in rows:
            self.menu_rows.append((title, y))
            k = len(opts)
            m = W * 0.05
            gap = W * 0.015
            bw = (W - 2 * m - gap * (k - 1)) / k
            for i, (val, lab) in enumerate(opts):
                rect = (int(m + i * (bw + gap)), int(y + unit * 0.30), int(bw), int(rh))
                self.menu_buttons.append((attr, val, rect, lab))
            y += unit * 1.05
        pw = int(W * 0.7)
        py = int(y + unit * 0.2)
        self.menu_play = (int((W - pw) / 2), py, pw, int(unit * 0.85))
        self.menu_resume = (int((W - pw) / 2), int(py + unit * 1.0), pw, int(unit * 0.62))
        self.menu_unit = unit

    def draw_menu(self):
        scr = self.screen
        th = self.theme
        self.build_menu()
        scr.blit(self.bg(), (0, 0))
        W, H = self.W, self.H
        u = self.menu_unit
        # قطع زخرفية
        self.b2.setup((0, 0, int(min(W, H) * 0.9), int(min(W, H) * 0.9)), th, False)
        big = int(u * 1.45)
        for i, p in enumerate("KQ"):
            sp = pygame.transform.smoothscale(self.b2.sprites[p], (big, big))
            scr.blit(sp, (int(W * 0.5 + (i - 0.5) * big * 1.05 - big / 2), int(u * 0.1)))
        text(scr, "ROYAL CHESS", int(u * 0.62), th["gold"], (W // 2, int(u * 1.82)))
        for title, y in self.menu_rows:
            text(scr, title, int(u * 0.28), (214, 204, 184), (int(W * 0.05), int(y + u * 0.14)),
                 anchor="midleft", shadow=False)
        cur = {"mode": self.mode, "color": self.color, "level": self.level, "view": self.view, "theme_i": self.theme_i}
        for attr, val, rect, lab in self.menu_buttons:
            if attr == "color" and self.mode == "two":
                continue
            if attr == "level" and self.mode == "two":
                continue
            draw_button(scr, rect, lab, th, active=(cur[attr] == val), small=True)
        label = "Resume" if False else ("New Game" if self.started else "Play")
        draw_button(scr, self.menu_play, label, th, active=True)
        if self.started:
            draw_button(scr, self.menu_resume, "Resume game", th)

    # ---------- الإدخال ----------
    def on_down(self, p):
        self.down = p
        self.moved = False
        self.drag = None
        if self.screen_state != "play" or self.promo or (self.game.result and not self.over_dismissed):
            return
        if self.view == "2d" and self.human_turn():
            sq = self.b2.pick(p, self.flip)
            if sq is not None:
                piece = self.game.pos.b[sq]
                if piece and ((piece in WSET) == (self.game.pos.turn == 0)):
                    self.try_click(sq)
                    self.drag_cand = (sq, piece)
                    return
        self.drag_cand = None

    def on_move(self, p):
        if not self.down:
            return
        dx, dy = p[0] - self.down[0], p[1] - self.down[1]
        if not self.moved and dx * dx + dy * dy > 14 * 14:
            self.moved = True
        if not self.moved or self.screen_state != "play":
            return
        if self.view == "3d":
            if self.promo or (self.game.result and not self.over_dismissed):
                return
            self.b3.yaw -= (p[0] - self.last_pos[0]) * 0.35
            self.b3.pitch = max(16.0, min(82.0, self.b3.pitch + (p[1] - self.last_pos[1]) * 0.22))
        elif self.drag_cand and not self.promo:
            self.drag = (self.drag_cand[0], self.drag_cand[1], p)

    def on_up(self, p):
        d = self.down
        self.down = None
        if d is None:
            return
        if self.screen_state == "menu":
            self.menu_click(p)
            return
        if self.promo:
            for r, k in self.promo_rects:
                if r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]:
                    for m in self.promo:
                        if m[2] == k:
                            self.promo = None
                            self.play_move(m)
                            return
            return
        if self.game.result and not self.over_dismissed and not self.anim:
            for k, r, l in self.over_btns:
                if r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]:
                    if k == "again":
                        self.new_game()
                    else:
                        self.over_dismissed = True
            return
        # الأزرار
        for bt in self.buttons:
            if bt.hit(d) and bt.hit(p):
                self.button(bt.key)
                return
        if bt_any(self.buttons, d):
            return
        bx, by, bw, bh = self.L["board"]
        if self.view == "2d":
            if self.drag:
                sq = self.b2.pick(p, self.flip)
                src = self.drag[0]
                self.drag = None
                if sq is not None and sq != src:
                    self.sel = src
                    self.try_click(sq)
                return
            if self.moved:
                return
            if self.drag_cand and self.drag_cand[0] is not None and self.sel == self.drag_cand[0]:
                # لمسة أولى على قطعة: تم اختيارها بالفعل عند الضغط
                return
            sq = self.b2.pick(p, self.flip)
            if sq is not None:
                self.try_click(sq)
        else:
            if self.moved:
                return
            if bx <= p[0] < bx + bw and by <= p[1] < by + bh:
                sq = self.b3.pick(p)
                if sq is not None:
                    self.try_click(sq)

    def menu_click(self, p):
        for attr, val, r, lab in self.menu_buttons:
            if r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]:
                if (attr in ("color", "level")) and self.mode == "two":
                    continue
                if attr == "theme_i":
                    self.theme_i = val
                elif attr == "view":
                    self.view = val
                    if self.started:
                        pass
                else:
                    setattr(self, attr, val)
                return
        r = self.menu_play
        if r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]:
            self.new_game()
            return
        r = self.menu_resume
        if self.started and r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]:
            self.screen_state = "play"

    def button(self, k):
        if k == "view":
            self.view = "3d" if self.view == "2d" else "2d"
            self.say("3D view" if self.view == "3d" else "2D view")
        elif k == "undo":
            self.undo()
        elif k == "hint":
            self.ask_hint()
        elif k == "flip":
            self.flip = not self.flip
            self.b3.flip = self.flip
        elif k == "new":
            self.new_game()
        elif k == "menu":
            self.screen_state = "menu"
        elif k == "rotL":
            self.b3.yaw -= 25
        elif k == "rotR":
            self.b3.yaw += 25
        elif k == "tiltU":
            self.b3.pitch = min(82.0, self.b3.pitch + 8)
        elif k == "tiltD":
            self.b3.pitch = max(16.0, self.b3.pitch - 8)
        elif k == "zoomI":
            self.b3.zoom = min(1.6, self.b3.zoom + 0.1)
        elif k == "zoomO":
            self.b3.zoom = max(0.6, self.b3.zoom - 0.1)

    # ---------- الحلقة الرئيسية ----------
    def step(self):
        """إطار واحد: أحداث ← تحديث ← رسم. تعيد False عند الخروج."""
        running = True
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                if self.screen_state == "play":
                    self.screen_state = "menu"
                else:
                    running = False
            elif ev.type == pygame.MOUSEBUTTONDOWN and getattr(ev, "button", 1) == 1:
                self.last_pos = ev.pos
                self.on_down(ev.pos)
            elif ev.type == pygame.MOUSEMOTION:
                self.on_move(ev.pos)
                self.last_pos = ev.pos
            elif ev.type == pygame.MOUSEBUTTONUP and getattr(ev, "button", 1) == 1:
                self.on_up(ev.pos)
        self.screen = pygame.display.get_surface()
        self.layout()
        self.update()
        if self.screen_state == "menu":
            self.draw_menu()
        else:
            self.make_buttons()
            self.draw_play()
        pygame.display.flip()
        return running

    def run(self):
        self.last_pos = (0, 0)
        while self.step():
            self.clock.tick(40)
        pygame.quit()


def bt_any(buttons, p):
    return any(b.hit(p) for b in buttons)


def main():
    App().run()


if __name__ == "__main__":
    main()
