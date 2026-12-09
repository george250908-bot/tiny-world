"""Tiny World v2 — a deterministic, event-logged village simulation.

Design charter (see CHARTER.md): build conditions, never scripts.
Every life node is logged; daily labour is aggregated yearly.
Stdlib only. One turn = one year.
"""
import json, math, random
from dataclasses import dataclass, field

SCHEMA = "2.0"

SURNAMES = list("山川林石云月星风雨雪松柏柳桑枫竹梅兰菊荷芦苇泉溪潭峰岩沙汀洲岛原野田陌阡陌谷河湖海岭岫屿浦")
GIVEN = list("禾岚满枝苗舒槿野实水烛露茶颜澜桥声清光冬萤秋雨晴木舟影珂摇弦雪谷梧晚河川朝芜宁安平乐康勤俭诚信义礼智仁勇刚柔慧敏静雅文武耕织牧樵渔陶冶织")
TRAITS = ("caution", "generous", "curious", "sociable", "diligent", "honest")
SKILLS = ("farming", "herding", "craft", "letters", "trade", "medicine")
# trade a person may take up once conditions allow: skill -> label
TRADES = {"farming": "农夫", "herding": "牧人", "craft": "匠人",
          "letters": "教书人", "trade": "行商", "medicine": "医者"}
WEATHERS = ["mild", "rainy", "dry", "stormy"]
WFACT = {"mild": 1.0, "rainy": 1.3, "dry": 0.62, "stormy": 0.8}

def clamp(x, lo=0.02, hi=0.98):
    return max(lo, min(hi, x))

@dataclass
class Person:
    id: str
    name: str
    sex: str
    age: int
    alive: bool = True
    traits: dict = field(default_factory=dict)
    skills: dict = field(default_factory=dict)
    parents: list = field(default_factory=list)
    partner: str = None
    children: list = field(default_factory=list)
    land: float = 0.0          # plots worked
    food: float = 3.0
    wealth: float = 2.0        # stored goods/tools value
    trade: str = "farming"     # primary livelihood (skill key)
    master: str = None         # apprenticeship
    employer: str = None       # wage labour: whose land I work
    wish: dict = None          # {kind, label, born_turn, state}
    fame: float = 0.0          # reputation, -1..1 (village memory of you)
    deeds: int = 0             # remembered good deeds
    stains: int = 0            # remembered bad deeds
    close: dict = field(default_factory=dict)    # pid -> closeness 0..1
    favour: dict = field(default_factory=dict)   # pid -> balance (+ they owe me / - I owe)

class World:
    def __init__(self, seed=20261208, founders=48, emit=None):
        self.rng = random.Random(seed)
        self.seed = seed
        self.turn = 0
        self.emit = emit or (lambda e: None)
        self.people = {}
        self.next_person = 1
        self.next_msg = 1
        self.messages = {}       # mid -> {text, origin, parent, hops, heard:set}
        self.land_total = 90.0   # arable plots in the valley
        self.waste = 220.0       # reclaimable waste land
        self.irrigated = 0.0     # plots upgraded by the canal
        self.canal = {"proposed": False, "labour": 0.0, "needed": 200.0, "done": False, "proposer": None}
        self.weather = "mild"
        self.last_harvest = 0.0
        self.used_names = set()
        self.stats = {"births": 0, "deaths": 0}
        for _ in range(founders):
            self._create(age=self.rng.randint(16, 55), founding=True)
        ids = list(self.people)
        for p in self.people.values():
            if self.rng.random() < 0.7:
                p.land = 1.0
        self._emit("world_started", seed=seed, founders=founders,
                   note="山谷里有一条旧水渠，修好后能让旱季收成增加。")
        self._broadcast("山谷里有一条旧水渠，修好后能让旱季收成增加。", ids[0], forced=True)

    # ---------- basics ----------
    def _emit(self, etype, **data):
        self.emit({"schema": SCHEMA, "turn": self.turn, "type": etype, "data": data})

    def _name(self):
        for _ in range(200):
            n = self.rng.choice(SURNAMES) + self.rng.choice(GIVEN) + self.rng.choice(GIVEN)
            if n not in self.used_names:
                self.used_names.add(n)
                return n
        n = self.rng.choice(SURNAMES) + self.rng.choice(GIVEN) + self.rng.choice(GIVEN) + self.rng.choice(GIVEN)
        self.used_names.add(n)
        return n

    def _draw_traits(self, parents=None):
        t = {}
        spike = self.rng.random() < 0.25          # one in four is a "偏才"
        spike_key = self.rng.choice(TRAITS) if spike else None
        spike_high = self.rng.random() < 0.6
        for k in TRAITS:
            if parents:
                base = sum(self.people[x].traits[k] for x in parents if x in self.people) / max(1, len([x for x in parents if x in self.people]))
                v = base + self.rng.gauss(0, 0.11)
            elif k == spike_key:
                v = self.rng.betavariate(5, 1.4) if spike_high else self.rng.betavariate(1.4, 5)
            else:
                v = self.rng.betavariate(2, 2)
            t[k] = clamp(v, 0.03, 0.97)
        return t

    def _create(self, age=0, parents=None, founding=False):
        i = self.next_person; self.next_person += 1
        pid = f"P{i:05d}"
        p = Person(pid, self._name(), self.rng.choice(["F", "M"]), age)
        p.traits = self._draw_traits(parents)
        p.skills = {k: self.rng.uniform(0.05, 0.4) for k in SKILLS}
        if parents:
            p.parents = list(parents)
            for par in parents:
                if par in self.people:
                    self.people[par].children.append(pid)
                    p.close[par] = clamp(0.55 + self.rng.gauss(0, 0.18))   # parental bond varies
                    self.people[par].close[pid] = clamp(0.5 + self.rng.gauss(0, 0.22))  # favouritism is real
            p.food = 2.5
        self.people[pid] = p
        if not founding:
            self.stats["births"] += 1
            self._emit("birth", actor=pid, name=p.name, parents=parents or [])
        return p

    def alive(self):
        return [p for p in self.people.values() if p.alive]

    def _moment(self, p, feeling, cause, **kw):
        self._emit("moment", actor=p.id, name=p.name, feeling=feeling, cause=cause, **kw)

    def _remember(self, a, b, delta_close=0.0, delta_favour=0.0):
        if a == b or a not in self.people or b not in self.people:
            return
        pa = self.people[a]
        if delta_close:
            pa.close[b] = clamp(pa.close.get(b, 0.3) + delta_close, 0.0, 1.0)
        if delta_favour:
            pa.favour[b] = round(pa.favour.get(b, 0.0) + delta_favour, 2)

    # ---------- speech & rumour ----------
    def _broadcast(self, text, sender, forced=False, parent=None):
        mid = f"M{self.next_msg:06d}"; self.next_msg += 1
        self.messages[mid] = {"text": text, "origin": sender, "parent": parent, "hops": 0,
                              "root": mid, "heard": {sender}, "born": self.turn, "told_by": set()}
        self._emit("message_origin" if parent is None else "message_distortion",
                   message_id=mid, parent_message_id=parent, sender=sender, text=text)
        return mid

    def _spread(self):
        alive = self.alive()
        if not alive:
            return
        # news goes stale: only fresh messages travel, old ones are pruned
        for mid in [m for m, v in self.messages.items() if self.turn - v.get("born", 0) > 4]:
            del self.messages[mid]
        for mid, m in list(self.messages.items()):
            if m["hops"] >= 5 or self.turn - m.get("born", 0) > 2:
                continue
            root = m.get("root", mid)
            candidates = [p for p in alive if p.id not in m["heard"]]
            self.rng.shuffle(candidates)
            for p in candidates[:5]:                     # a rumour reaches a few ears per year
                if self.rng.random() > 0.25 + 0.45 * p.traits["curious"]:
                    continue
                m["heard"].add(p.id)
                self._emit("message_heard", message_id=mid, listener=p.id)
                rate = clamp(0.02 + 0.09 * (1 - p.traits["curious"]) + 0.08 * (1 - p.traits["caution"])
                             + 0.06 * (1 - p.traits["sociable"]), 0.01, 0.4)
                # each person re-tells a given story at most once, ever
                if p.id not in m.get("told_by", set()) and self.rng.random() < rate:
                    m.setdefault("told_by", set()).add(p.id)
                    text = m["text"]
                    if self.rng.random() < 0.5:
                        text = text.rstrip("。") + ("，据说如此" if p.traits["caution"] > 0.5 else "，而且好处大着呢")
                    child = f"M{self.next_msg:06d}"; self.next_msg += 1
                    self.messages[child] = {"text": text, "origin": p.id, "parent": mid, "root": root,
                                            "hops": m["hops"] + 1, "heard": {p.id}, "born": self.turn,
                                            "told_by": set(m.get("told_by", set()))}
                    self._emit("message_transmission", message_id=child, parent_message_id=mid,
                               listener=p.id, original_text=m["text"], transmitted_text=text,
                               distortion_rate=round(rate, 3), hops=m["hops"] + 1)

    def _chatter(self):
        """Residents originate messages: news, proposals, grievances, praise."""
        alive = self.alive()
        scale = min(1.0, 120 / max(1, len(alive)))
        for p in alive:
            if self.rng.random() > (0.05 + 0.1 * p.traits["sociable"]) * scale:
                continue
            roll = self.rng.random()
            if not self.canal["done"] and not self.canal["proposed"] and roll < 0.12 \
               and p.traits["diligent"] > 0.55 and p.age > 25:
                self.canal["proposed"] = True
                self.canal["proposer"] = p.id
                self._broadcast(f"{p.name}说：那条旧水渠，咱们几代人把它修好吧。", p.id)
                self._emit("proposal", actor=p.id, topic="canal")
            elif roll < 0.3:
                top = max(alive, key=lambda x: x.deeds - x.stains)
                if top.deeds >= 3 and top.id != p.id:
                    self._broadcast(f"村里人说，{top.name}是个靠得住的人。", p.id)
            elif roll < 0.38:
                bad = min(alive, key=lambda x: x.fame)
                if bad.stains >= 3 and bad.id != p.id:
                    self._broadcast(f"村里人说，{bad.name}那事做得不地道。", p.id)

    # ---------- wishes & drift ----------
    WISH_POOL = [
        ("mastery", "把手艺练到师傅的份上"),
        ("land", "拥有自己的田地"),
        ("house", "盖一间自己的屋子"),
        ("letters_child", "让孩子识字"),
        ("store", "攒下过冬的粮，不求人"),
        ("canal", "把旧水渠修好"),
        ("repay", "报答帮过我的人"),
        ("journey", "走出山谷去看看"),
        ("family", "守好这个家"),
    ]

    def _give_wish(self, p):
        kind, label = self.rng.choice(self.WISH_POOL)
        if kind == "canal" and self.canal["done"]:
            kind, label = "mastery", "把手艺练到师傅的份上"
        p.wish = {"kind": kind, "label": label, "born_turn": self.turn, "state": "active"}
        self._emit("wish_set", actor=p.id, name=p.name, wish=label)

    def _wish_check(self, p):
        w = p.wish
        if not w or w["state"] != "active":
            return
        k = w["kind"]
        done = False
        if k == "mastery":
            done = p.skills[p.trade] > 0.85
        elif k == "land":
            done = p.land >= 2.0
        elif k == "house":
            done = p.wealth > 25
        elif k == "letters_child":
            done = any(c in self.people and self.people[c].skills["letters"] > 0.5 for c in p.children)
        elif k == "store":
            done = p.food > 12
        elif k == "canal":
            done = self.canal["done"]
        elif k == "repay":
            done = all(v <= 0.5 for v in p.favour.values()) and any(v < 0 for v in p.favour.values())
        elif k == "journey":
            done = p.traits["curious"] > 0.8 and p.age > 40
        elif k == "family":
            done = p.age > 60 and any(c in self.people and self.people[c].alive for c in p.children)
        if done:
            w["state"] = "fulfilled"
            self._emit("wish_fulfilled", actor=p.id, name=p.name, wish=w["label"], age=p.age)
            self._moment(p, "joy", "wish_fulfilled", wish=w["label"])
            p.traits["diligent"] = clamp(p.traits["diligent"] + 0.05)

    def _drift(self, p):
        for k in TRAITS:
            p.traits[k] = clamp(p.traits[k] + self.rng.gauss(0, 0.008), 0.03, 0.97)

    # ---------- livelihood ----------
    def _apprentice(self):
        alive = self.alive()
        masters = [p for p in alive if max(p.skills.values()) > 0.65 and p.age >= 25]
        for p in alive:
            if p.master or not (14 <= p.age <= 22) or not masters:
                continue
            best = max(p.skills, key=lambda k: p.skills[k])
            cands = [m for m in masters if m.id != p.id and m.skills[best] > 0.65]
            if cands and self.rng.random() < 0.3:
                m = self.rng.choice(cands)
                p.master = m.id
                self._emit("apprenticeship", actor=p.id, name=p.name, master=m.id, master_name=m.name, skill=best)
                self._remember(p.id, m.id, delta_close=0.25)

    def _take_up_trade(self):
        alive = self.alive()
        pop = len(alive)
        for p in alive:
            if p.age < 20 or p.trade != "farming":
                continue
            best = max(SKILLS, key=lambda k: p.skills[k])
            if best == "farming" or p.skills[best] < 0.55:
                continue
            # a niche exists only when the village is big enough and short of that trade
            have = sum(1 for q in alive if q.trade == best)
            need = {"craft": pop / 25, "herding": pop / 18, "letters": pop / 60,
                    "trade": pop / 45, "medicine": pop / 55}.get(best, 0)
            if have < max(1, need) and self.rng.random() < 0.25:
                p.trade = best
                self._emit("took_up_trade", actor=p.id, name=p.name, trade=TRADES[best], age=p.age)
                self._moment(p, "joy", "took_up_trade", trade=TRADES[best])

    def _produce(self):
        w = WFACT[self.weather]
        total = 0.0
        alive = self.alive()
        # wage labour: the landless work the landed's fields for a food wage
        employers = [p for p in alive if p.trade == "farming" and p.land >= 1.2
                     and p.skills["farming"] > 0.4 and p.age >= 18]
        slots = {e.id: 3 for e in employers}
        for p in alive:
            if p.trade != "farming" or p.land >= 0.3 or not (14 <= p.age <= 62):
                if p.employer is not None:
                    p.employer = None
                continue
            cur = self.people.get(p.employer) if p.employer else None
            if cur is None or not cur.alive or slots.get(cur.id, 0) <= 0:
                cands = [e for e in employers if slots.get(e.id, 0) > 0]
                cur = self.rng.choice(cands) if cands else None
                if cur is not None and p.employer != cur.id:
                    p.employer = cur.id
                    self._emit("hired", actor=p.id, name=p.name, employer=cur.id, employer_name=cur.name)
            if cur is not None:
                slots[cur.id] -= 1
                bonus = cur.land * 0.9 * (0.5 + p.skills["farming"]) * w
                cur.food += bonus; total += bonus
                wage = min(1.35, cur.food)
                cur.food -= wage; p.food += wage
                p.skills["farming"] = clamp(p.skills["farming"] + 0.008, 0.0, 1.2)
        for p in alive:
            if p.age < 12:
                continue
            if p.master and self.people.get(p.master) and self.people[p.master].alive:
                m = self.people[p.master]
                best = max(p.skills, key=lambda k: m.skills[k])
                p.skills[best] = clamp(p.skills[best] + 0.025, 0.0, 1.2)
            for k in SKILLS:
                if k == p.trade:
                    p.skills[k] = clamp(p.skills[k] + 0.006 + 0.01 * p.traits["diligent"], 0.0, 1.2)
            best_hobby = max(p.skills, key=lambda k: p.skills[k])
            if best_hobby != p.trade:
                p.skills[best_hobby] = clamp(p.skills[best_hobby] + 0.004, 0.0, 1.2)
            if p.trade == "farming":
                irr = 1.35 if self.canal["done"] else 1.0
                y = p.land * (3.2 + 4.5 * p.skills["farming"]) * w * irr
                p.food += y; total += y
            elif p.trade == "herding":
                y = (1.6 + 3.0 * p.skills["herding"]) * (0.8 + 0.4 * w)
                p.food += y; total += y
            elif p.trade == "craft":
                p.wealth += 1.2 + 3.2 * p.skills["craft"]
            elif p.trade == "trade":
                p.wealth += 0.8 + 2.4 * p.skills["trade"]
            elif p.trade == "medicine":
                p.wealth += 0.6 + 1.8 * p.skills["medicine"]
            elif p.trade == "letters":
                p.wealth += 0.5 + 1.5 * p.skills["letters"]
                for c in p.children:
                    if c in self.people:
                        self.people[c].skills["letters"] = clamp(self.people[c].skills["letters"] + 0.01, 0, 1.2)
        self.last_harvest = round(total, 2)
        self._emit("harvest", total_food=self.last_harvest, weather=self.weather)

    # ---------- exchange: trade, help, theft ----------
    def _exchange(self):
        alive = self.alive()
        for p in alive:
            if p.age < 14:
                continue
            # buy food with wealth when hungry and poor in food
            if p.food < 1.5 and p.wealth > 0.5:
                sellers = [q for q in alive if q.id != p.id and q.food > 6]
                if sellers:
                    q = self.rng.choice(sellers)
                    amt = min(2.0, q.food - 4)
                    price = round(amt * (1.1 - 0.3 * q.traits["generous"]), 2)
                    if p.wealth >= price:
                        p.food += amt; q.food -= amt; p.wealth -= price; q.wealth += price
                        self._emit("trade", buyer=p.id, seller=q.id, food=amt, price=price)
            # traders stock food in fat years to sell in lean ones
            if p.trade == "trade" and p.wealth > 6 and p.food < 5:
                sellers = [q for q in alive if q.id != p.id and q.food > 10]
                if sellers:
                    q = self.rng.choice(sellers)
                    amt = min(3.0, q.food - 8)
                    price = round(amt * 0.9, 2)
                    if p.wealth >= price:
                        p.food += amt; q.food -= amt; p.wealth -= price; q.wealth += price
                        self._emit("trade", buyer=p.id, seller=q.id, food=amt, price=price, stocking=True)
            # help: the generous feed the hungry they are close to
            if p.food < 0.8:
                donors = [q for q in alive if q.id != p.id and q.food > 5 and q.traits["generous"] > 0.38
                          and (p.close.get(q.id, 0) > 0.3 or q.close.get(p.id, 0) > 0.3 or self.rng.random() < 0.2)]
                if donors:
                    q = max(donors, key=lambda x: x.traits["generous"])
                    amt = min(1.5, q.food - 3)
                    q.food -= amt; p.food += amt
                    self._emit("help", giver=q.id, receiver=p.id, amount=round(amt, 2))
                    self._remember(p.id, q.id, delta_close=0.12, delta_favour=1.0)
                    self._remember(q.id, p.id, delta_close=0.06)
                    q.deeds += 1
                # theft: hunger + low honesty, aimed at the well-stocked
                elif p.traits["honest"] < 0.35 and self.rng.random() < 0.4:
                    rich = [q for q in alive if q.id != p.id and q.food > 8]
                    if rich:
                        q = self.rng.choice(rich)
                        amt = min(1.8, q.food - 5)
                        q.food -= amt; p.food += amt
                        caught = self.rng.random() < 0.45
                        self._emit("theft", thief=p.id, victim=q.id, amount=round(amt, 2), caught=caught)
                        if caught:
                            p.stains += 1; p.fame = clamp(p.fame - 0.15, -1, 1)
                            self._remember(q.id, p.id, delta_close=-0.3, delta_favour=-1.5)
                            self._moment(q, "anger", "stolen_from", by=p.id)
                        else:
                            self._remember(p.id, q.id, delta_favour=-0.8)
            # repay a favour when able
            owes = [x for x, v in p.favour.items() if v < -0.9 and x in self.people and self.people[x].alive]
            if owes and p.food > 5 and self.rng.random() < 0.3:
                q = self.people[owes[0]]
                amt = min(1.2, p.food - 3)
                p.food -= amt; q.food += amt
                p.favour[q.id] = round(p.favour[q.id] + 1.0, 2)
                self._emit("repay", actor=p.id, to=q.id, amount=round(amt, 2))
                self._remember(q.id, p.id, delta_close=0.08)

    def _claim_land(self):
        """The frontier: claim commons, or reclaim waste into new arable.
        Carrying capacity is earned by the residents, never granted."""
        allocated = sum(p.land for p in self.alive())
        for p in self.alive():
            if p.age < 16 or p.land >= 1.0:
                continue
            free = self.land_total - allocated
            if free > 0.05 and self.rng.random() < 0.5:
                take = min(1.0 - p.land, free)
                p.land += take; allocated += take
                self._emit("land_claimed", actor=p.id, name=p.name, plots=round(take, 2))
            elif self.waste > 0 and p.traits["diligent"] > 0.45 and self.rng.random() < 0.3:
                self.waste -= 1.0; self.land_total += 1.0; p.land += 1.0; allocated += 1.0
                self._emit("land_reclaimed", actor=p.id, name=p.name, plots=1.0)

    def _canal_work(self):
        if self.canal["done"]:
            return
        prop = self.people.get(self.canal["proposer"]) if self.canal["proposer"] else None
        if self.canal["proposed"] and (prop is None or not prop.alive):
            # the cause outlives or dies with its champion; a stalled work can be re-proposed
            self.canal["proposed"] = False
            self.canal["labour"] *= 0.5
            self.canal["proposer"] = None
        if not self.canal["proposed"]:
            return
        hands = 0.0
        for p in self.alive():
            if not (16 <= p.age <= 60):
                continue
            joins = p.id == self.canal["proposer"] or \
                (self.rng.random() < 0.1 + 0.3 * p.traits["diligent"]
                 and p.close.get(self.canal["proposer"], 0) > 0.15) or \
                (p.traits["diligent"] > 0.55 and self.rng.random() < 0.08)
            if joins:
                hands += 1.0
                if self.rng.random() < 0.1:
                    p.food = max(0.0, p.food - 0.3)
        if hands:
            self.canal["labour"] += hands
            if self.canal["labour"] >= self.canal["needed"]:
                self.canal["done"] = True
                self.irrigated = self.land_total * 0.5
                self.land_total += 30.0    # the canal opens riverside plots
                self.waste = max(0.0, self.waste - 30.0)
                self._emit("canal_completed", labour=round(self.canal["labour"], 1),
                           proposer=self.canal["proposer"])
                self._broadcast("旧水渠修好了，水进田里了。", self.canal["proposer"] or "P00001")
                prop = self.people.get(self.canal["proposer"])
                if prop and prop.alive:
                    prop.deeds += 5; prop.fame = clamp(prop.fame + 0.4, -1, 1)
                    self._moment(prop, "joy", "canal_completed")

    # ---------- family ----------
    def _family(self):
        alive = self.alive()
        singles = [p for p in alive if p.partner is None and 18 <= p.age <= 46]
        self.rng.shuffle(singles)
        for p in singles:
            if p.partner:
                continue
            mates = [q for q in singles if q.id != p.id and q.partner is None and q.sex != p.sex
                     and abs(q.age - p.age) <= 14]
            if not mates:
                continue
            q = max(mates, key=lambda x: (1 - abs(p.traits["sociable"] - x.traits["sociable"]))
                    + 0.3 * (p.close.get(x.id, 0) + x.close.get(p.id, 0)) + self.rng.random() * 0.3)
            if self.rng.random() < 0.7:
                p.partner = q.id; q.partner = p.id
                p.close[q.id] = clamp(0.6 + self.rng.gauss(0, 0.15)); q.close[p.id] = clamp(0.6 + self.rng.gauss(0, 0.15))
                self._emit("marriage", partners=[p.id, q.id], names=[p.name, q.name])
                self._moment(p, "joy", "married", partner=q.name)
                self._moment(q, "joy", "married", partner=p.name)
        # births: gated by the household's food, never by a head-count cap
        pop = len(alive)
        for p in alive:
            if p.partner and p.sex == "F" and 19 <= p.age <= 44:
                q = self.people.get(p.partner)
                surplus = clamp(((p.food + q.food) - 2.0) / 8.0, 0.4, 1.0) if q else 0
                if q and q.alive and (p.food + q.food) > 3.0 and self.rng.random() < 0.22 * surplus:
                    child = self._create(parents=[p.id, q.id])
                    self._emit("family_event", text=f"{p.name}与{q.name}家迎来了新生儿{child.name}。")
                    self._moment(p, "joy", "child_born", child=child.name)
                    self._moment(q, "joy", "child_born", child=child.name)

    # ---------- disaster ----------
    def _disaster(self):
        roll = self.rng.random()
        kind = None
        if roll < 0.008:
            kind = "earthquake"
        elif roll < 0.02:
            kind = "flood"
        elif roll < 0.035:
            kind = "epidemic"
        if not kind:
            return
        alive = self.alive()
        self._emit("disaster", kind=kind, population=len(alive))
        if kind == "epidemic":
            for p in alive:
                risk = 0.03 + (0.06 if p.age > 65 or p.age < 5 else 0)
                if self.rng.random() < risk:
                    self._kill(p, "epidemic")
            return
        # quake / flood: the personality census of a village
        for p in alive:
            if p.age < 14:
                continue
            kin_near = [c for c in p.close if c in self.people and self.people[c].alive and p.close[c] > 0.55]
            if kin_near and self.rng.random() < 0.5 + 0.3 * p.traits["generous"]:
                who = self.rng.choice(kin_near)
                self._emit("rescue", actor=p.id, name=p.name, saved=who, saved_name=self.people[who].name, during=kind)
                p.deeds += 1; p.fame = clamp(p.fame + 0.08, -1, 1)
                self._remember(who, p.id, delta_close=0.2, delta_favour=1.2)
            elif p.food < 2 and p.traits["honest"] < 0.4 and self.rng.random() < 0.4:
                rich = [q for q in alive if q.id != p.id and q.food > 7]
                if rich:
                    q = self.rng.choice(rich)
                    amt = min(2.0, q.food - 4); q.food -= amt; p.food += amt
                    self._emit("looting", actor=p.id, name=p.name, victim=q.id, amount=round(amt, 2), during=kind)
                    p.stains += 1; p.fame = clamp(p.fame - 0.2, -1, 1)
        if kind == "flood" and self.canal["done"] and self.rng.random() < 0.3:
            self.canal["done"] = False; self.canal["labour"] = self.canal["needed"] * 0.4
            self.irrigated = 0.0
            self._emit("canal_broken", cause="flood")

    # ---------- aging, death, remembrance ----------
    def _kill(self, p, cause):
        p.alive = False
        self.stats["deaths"] += 1
        self._emit("death", person=p.id, name=p.name, age=p.age, cause=cause)
        if p.wish and p.wish["state"] == "active":
            p.wish["state"] = "unfulfilled"
            self._emit("wish_unfulfilled", actor=p.id, name=p.name, wish=p.wish["label"], age=p.age)
        if p.partner and p.partner in self.people and self.people[p.partner].alive:
            wid = self.people[p.partner]
            wid.partner = None
            self._moment(wid, "grief", "spouse_died", partner=p.name)
            wid.traits["sociable"] = clamp(wid.traits["sociable"] - 0.06)
            if wid.wish and wid.wish["kind"] != "family" and self.rng.random() < 0.4:
                wid.wish = {"kind": "family", "label": "守好这个家", "born_turn": self.turn, "state": "active"}
        for c in p.children:
            if c in self.people and self.people[c].alive:
                self._moment(self.people[c], "grief", "parent_died", parent=p.name)
        # the village remembers, imperfectly
        if self.rng.random() < 0.8:
            teller = self.rng.choice(self.alive()) if self.alive() else None
            if teller:
                self._broadcast(f"{p.name}在{p.age}岁时离世。", teller.id)
        # land returns to the commons; the eldest inherits the bulk, the rest share the remainder
        kids = [c for c in p.children if c in self.people and self.people[c].alive]
        if kids and p.land > 0:
            self.people[kids[0]].land += p.land * 0.7
            if len(kids) > 1:
                share = p.land * 0.3 / (len(kids) - 1)
                for c in kids[1:]:
                    self.people[c].land += share
        p.land = 0.0

    def _aging(self):
        for p in list(self.alive()):
            p.age += 1
            # household provisioning: kin with surplus quietly feed their own first
            if p.food < 0.62:
                kin = ([p.partner] if p.partner else []) + list(p.parents) + list(p.children)
                for k in kin:
                    if k and k in self.people and self.people[k].alive and self.people[k].food > 3.0:
                        self.people[k].food -= 0.62 - p.food
                        p.food = 0.62
                        break
            eaten = min(p.food, 0.62); p.food -= eaten
            fed = eaten / 0.62
            # elder care: children who are close feed their old parents
            if p.age >= 68 and fed < 0.7:
                for c in p.children:
                    if c in self.people and self.people[c].alive and self.people[c].food > 4 \
                       and p.close.get(c, 0) > 0.45 and self.people[c].close.get(p.id, 0) > 0.4:
                        self.people[c].food -= 0.4; p.food += 0.4
                        fed = min(1.0, fed + 0.6)
                        self._emit("elder_care", child=c, parent=p.id)
                        break
            self._drift(p)
            self._wish_check(p)
            chance = 0.0004 + max(0, p.age - 72) * 0.0016 + max(0, 0.5 - fed) * 0.03
            if fed < 0.25:
                chance += 0.01
            if p.age > 108:
                chance = 0.22
            if self.rng.random() < chance:
                cause = "old_age" if p.age > 65 else ("hunger" if fed < 0.3 else "illness")
                self._kill(p, cause)

    # ---------- turn ----------
    def step(self):
        self.turn += 1
        self.weather = self.rng.choices(WEATHERS, weights=[0.52, 0.2, 0.17, 0.11])[0]
        self._emit("weather", weather=self.weather)
        self._claim_land()
        self._produce()
        self._exchange()
        self._canal_work()
        self._apprentice()
        self._take_up_trade()
        self._chatter()
        self._spread()
        self._family()
        self._disaster()
        self._aging()
        for p in self.alive():
            if p.wish is None and p.age >= 14:
                self._give_wish(p)
        if self.turn % 10 == 0:
            alive = self.alive()
            if alive:
                wealth = sorted(x.food + x.wealth for x in alive)
                self._emit("census", population=len(alive),
                           mean_age=round(sum(x.age for x in alive) / len(alive), 2),
                           wealth_median=round(wealth[len(wealth) // 2], 2),
                           trades={t: sum(1 for x in alive if x.trade == t) for t in SKILLS},
                           canal_done=self.canal["done"])

    def run(self, turns):
        for _ in range(turns):
            self.step()

    # ---------- persistence ----------
    def snapshot(self):
        import dataclasses
        return {"turn": self.turn, "next_person": self.next_person, "next_msg": self.next_msg,
                "canal": self.canal, "irrigated": self.irrigated,
                "used_names": sorted(self.used_names), "stats": self.stats,
                "people": [dataclasses.asdict(p) for p in self.people.values()],
                "messages": {k: {**v, "heard": sorted(v["heard"]),
                                 "told_by": sorted(v.get("told_by", set()))}
                             for k, v in self.messages.items()}}

    @classmethod
    def restore(cls, snap, seed, emit=None):
        w = cls.__new__(cls)
        w.rng = random.Random(seed + snap["turn"])
        w.seed = seed; w.turn = snap["turn"]; w.emit = emit or (lambda e: None)
        w.next_person = snap["next_person"]; w.next_msg = snap["next_msg"]
        w.canal = snap["canal"]; w.irrigated = snap["irrigated"]
        w.land_total = 90.0; w.waste = 220.0; w.weather = "mild"; w.last_harvest = 0.0
        w.used_names = set(snap["used_names"]); w.stats = snap["stats"]
        w.people = {d["id"]: Person(**d) for d in snap["people"]}
        w.messages = {k: {**v, "heard": set(v["heard"]), "told_by": set(v.get("told_by", []))}
                      for k, v in snap["messages"].items()}
        return w
