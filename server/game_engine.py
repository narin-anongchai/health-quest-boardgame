"""
Authoritative real-time game engine for Health Quest: What's the Matter?
Handles rooms (up to 6 players), 30-minute timer, Fever Time, turn management,
scoring (+/-), pharmacy cards, emergency duels, quarantine, and analytics.
"""

from __future__ import annotations

import random
import string
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .game_data import AVATARS, BOARD_TILES, PHARMACY_CARDS, QUESTIONS, VOCAB_REFERENCE

MAX_PLAYERS = 6
DEFAULT_DURATION_SECONDS = 30 * 60  # 30 minutes
ROLL_TIMEOUT = 25
QUESTION_TIMEOUT = 30
TARGET_TIMEOUT = 20
DUEL_TIMEOUT = 14
FEEDBACK_DURATION = 4


def _generate_room_code(existing: set[str]) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(200):
        code = "".join(random.choices(alphabet, k=4))
        if code not in existing:
            return code
    return "".join(random.choices(alphabet, k=6))


@dataclass
class Player:
    id: str
    token: str
    name: str
    avatar_id: str
    is_host: bool = False
    is_spectator: bool = False
    position: int = 0
    score: int = 0
    laps: int = 0
    shield: int = 0
    double_next: bool = False
    quarantined: bool = False
    connected: bool = True
    correct_count: int = 0
    wrong_count: int = 0
    duel_wins: int = 0
    cards_used: int = 0
    streak: int = 0
    best_streak: int = 0

    def to_dict(self) -> Dict[str, Any]:
        avatar = next((a for a in AVATARS if a["id"] == self.avatar_id), AVATARS[0])
        return {
            "id": self.id,
            "name": self.name,
            "avatar_id": self.avatar_id,
            "avatar_emoji": avatar["emoji"],
            "avatar_color": avatar["color"],
            "is_host": self.is_host,
            "is_spectator": self.is_spectator,
            "position": self.position,
            "score": self.score,
            "laps": self.laps,
            "shield": self.shield,
            "double_next": self.double_next,
            "quarantined": self.quarantined,
            "connected": self.connected,
            "correct_count": self.correct_count,
            "wrong_count": self.wrong_count,
            "duel_wins": self.duel_wins,
            "streak": self.streak,
            "best_streak": self.best_streak,
        }


@dataclass
class Room:
    code: str
    host_id: str
    duration_seconds: int = DEFAULT_DURATION_SECONDS
    remaining_seconds: int = DEFAULT_DURATION_SECONDS
    phase: str = "lobby"  # lobby | rolling | quarantine_choice | question | pharmacy_target | duel | feedback | finished
    paused: bool = False
    fever_time: bool = False
    players: Dict[str, Player] = field(default_factory=dict)
    turn_order: List[str] = field(default_factory=list)
    current_turn_index: int = 0
    round_number: int = 1
    phase_timer: int = 0
    last_dice: Optional[int] = None
    last_move: Optional[Dict[str, Any]] = None
    active_question: Optional[Dict[str, Any]] = None
    active_question_context: Optional[Dict[str, Any]] = None  # tile_type, win, lose, rescue
    active_card: Optional[Dict[str, Any]] = None
    duel_submissions: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    duel_started_at: float = 0.0
    feedback_data: Optional[Dict[str, Any]] = None
    advance_after_feedback: bool = True
    logs: List[Dict[str, Any]] = field(default_factory=list)
    used_question_ids: Dict[str, List[str]] = field(default_factory=lambda: {"vocab": [], "grammar": [], "dialogue": [], "duel": []})
    last_correct_option_idx: Optional[int] = None
    mistake_tracker: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)

    def active_players(self) -> List[Player]:
        return [self.players[pid] for pid in self.turn_order if pid in self.players and not self.players[pid].is_spectator]

    def current_player(self) -> Optional[Player]:
        if not self.turn_order:
            return None
        pid = self.turn_order[self.current_turn_index % len(self.turn_order)]
        return self.players.get(pid)

    def fever_threshold(self) -> int:
        # 5 minutes (300s) for standard 30-min game; proportional for short demos
        return min(300, max(60, self.duration_seconds // 6))

    def score_multiplier(self) -> int:
        return 2 if self.fever_time else 1

    def add_log(self, text: str, kind: str = "info") -> None:
        self.logs.append({
            "id": uuid.uuid4().hex[:8],
            "text": text,
            "kind": kind,
            "time_left": self.remaining_seconds,
        })
        if len(self.logs) > 40:
            self.logs = self.logs[-40:]

    def pick_avatar(self, requested: Optional[str]) -> str:
        taken = {p.avatar_id for p in self.players.values() if not p.is_spectator}
        valid_ids = [a["id"] for a in AVATARS]
        if requested in valid_ids and requested not in taken:
            return requested
        for a in AVATARS:
            if a["id"] not in taken:
                return a["id"]
        return requested if requested in valid_ids else AVATARS[0]["id"]

    def draw_question(self, category: str, mcq_only: bool = False) -> Dict[str, Any]:
        if category == "duel":
            pool = [q for q in QUESTIONS if q["format"] == "mcq"]
        elif category in ("boss", "virus", "rescue"):
            pool = [q for q in QUESTIONS if (not mcq_only or q["format"] == "mcq")]
        else:
            pool = [q for q in QUESTIONS if q["category"] == category and (not mcq_only or q["format"] == "mcq")]

        if not pool:
            pool = [q for q in QUESTIONS if q["format"] == "mcq"]

        used = self.used_question_ids.setdefault(category, [])
        available = [q for q in pool if q["id"] not in used]
        if not available:
            used.clear()
            available = list(pool)

        chosen = random.choice(available)
        used.append(chosen["id"])

        q_copy = dict(chosen)
        if q_copy["format"] == "mcq":
            opts = list(q_copy["options"])
            correct_ans = q_copy["answer"]
            # Shuffle options thoroughly and avoid repeating the exact same A/B/C/D slot back-to-back
            for _ in range(8):
                random.shuffle(opts)
                if len(opts) <= 1 or correct_ans not in opts:
                    break
                if opts.index(correct_ans) != self.last_correct_option_idx:
                    break
            if correct_ans in opts:
                self.last_correct_option_idx = opts.index(correct_ans)
            q_copy["options"] = opts
        elif q_copy["format"] == "scramble":
            words = list(q_copy["words"])
            # Ensure shuffled order differs from exact answer when possible
            for _ in range(5):
                random.shuffle(words)
                if " ".join(words) != q_copy["answer"]:
                    break
            q_copy["words"] = words
        return q_copy

    def record_mistake(self, question: Dict[str, Any]) -> None:
        qid = question["id"]
        if qid not in self.mistake_tracker:
            self.mistake_tracker[qid] = {
                "id": qid,
                "prompt": question["prompt"],
                "answer": question["answer"],
                "explanation": question["explanation"],
                "topic_tag": question.get("topic_tag", question["category"]),
                "category": question["category"],
                "misses": 0,
            }
        self.mistake_tracker[qid]["misses"] += 1

    def apply_score(self, player: Player, raw_delta: int, allow_double: bool = False, allow_shield: bool = True) -> Dict[str, Any]:
        """Applies score change with Fever Time multiplier, Double Dose, and Immunity Shield."""
        mult = self.score_multiplier()
        delta = raw_delta * mult
        blocked_by_shield = False
        used_double = False

        if delta > 0 and allow_double and player.double_next:
            delta *= 2
            player.double_next = False
            used_double = True

        if delta < 0 and allow_shield and player.shield > 0:
            player.shield -= 1
            delta = 0
            blocked_by_shield = True

        player.score += delta
        return {
            "delta": delta,
            "blocked_by_shield": blocked_by_shield,
            "used_double": used_double,
            "fever_mult": mult,
        }

    def start_game(self) -> List[Dict[str, Any]]:
        players = self.active_players()
        if not players:
            raise ValueError("ต้องมีผู้เล่นอย่างน้อย 1 คนจึงจะเริ่มเกมได้")
        random.shuffle(self.turn_order)
        self.current_turn_index = 0
        self.round_number = 1
        self.remaining_seconds = self.duration_seconds
        self.fever_time = False
        self.paused = False
        self.last_dice = None
        self.last_move = None
        self.active_question = None
        self.active_card = None
        self.feedback_data = None
        self.duel_submissions = {}
        self.mistake_tracker = {}
        for p in players:
            p.position = 0
            p.score = 0
            p.laps = 0
            p.shield = 0
            p.double_next = False
            p.quarantined = False
            p.correct_count = 0
            p.wrong_count = 0
            p.duel_wins = 0
            p.cards_used = 0
            p.streak = 0
            p.best_streak = 0

        self.add_log(f"เริ่มเกม Health Quest! จับเวลา {self.duration_seconds // 60} นาที ลุยเลย!", "system")
        self._begin_current_turn()
        return [{"type": "sound", "sound": "start"}]

    def _begin_current_turn(self) -> None:
        cp = self.current_player()
        if not cp:
            return
        self.active_question = None
        self.active_question_context = None
        self.active_card = None
        self.feedback_data = None
        self.duel_submissions = {}
        self.advance_after_feedback = True

        if cp.quarantined:
            self.phase = "quarantine_choice"
            self.phase_timer = TARGET_TIMEOUT
            self.add_log(f"🏥 {cp.name} อยู่ในห้องพักฟื้น (Quarantine) — เลือกวิธีออกจากโรงพยาบาล!", "warning")
        else:
            self.phase = "rolling"
            self.phase_timer = ROLL_TIMEOUT

    def _advance_turn(self) -> None:
        if not self.turn_order:
            return
        self.current_turn_index = (self.current_turn_index + 1) % len(self.turn_order)
        if self.current_turn_index == 0:
            self.round_number += 1
        self._begin_current_turn()

    def handle_quarantine_choice(self, player_id: str, choice: str) -> List[Dict[str, Any]]:
        cp = self.current_player()
        if self.phase != "quarantine_choice" or not cp or cp.id != player_id:
            return []

        events: List[Dict[str, Any]] = []
        if choice == "pay":
            res = self.apply_score(cp, -15, allow_double=False, allow_shield=True)
            cp.quarantined = False
            msg = (
                f"🛡️ โล่ป้องกันช่วย {cp.name} ออกจากห้องพักฟื้นฟรี!"
                if res["blocked_by_shield"]
                else f"💊 {cp.name} จ่ายค่ารักษา {res['delta']} คะแนน ออกจากห้องพักฟื้นและทอยเต๋าได้เลย!"
            )
            self.add_log(msg, "info")
            self.phase = "rolling"
            self.phase_timer = ROLL_TIMEOUT
            events.append({"type": "sound", "sound": "card"})
        elif choice == "rescue":
            q = self.draw_question("rescue", mcq_only=False)
            self.active_question = q
            self.active_question_context = {
                "tile_type": "quarantine_rescue",
                "title": "🏥 Rescue Quiz — ตอบถูกออกจากห้องพักฟื้นทันที!",
                "points_win": 15,
                "points_lose": -15,
            }
            self.phase = "question"
            self.phase_timer = QUESTION_TIMEOUT
            events.append({"type": "sound", "sound": "question"})
        else:  # skip
            cp.quarantined = False
            self.add_log(f"😴 {cp.name} พักฟื้นครบ 1 เทิร์น หายดีพร้อมลุยรอบหน้า!", "info")
            self._set_feedback(
                title=f"🏥 {cp.name} พักฟื้นครบ 1 ตา",
                subtitle="เทิร์นหน้าพร้อมเดินต่อได้ตามปกติ!",
                is_success=True,
                delta=0,
                advance=True,
            )
            events.append({"type": "sound", "sound": "step"})
        return events

    def handle_roll_dice(self, player_id: str, auto: bool = False) -> List[Dict[str, Any]]:
        cp = self.current_player()
        if self.phase != "rolling" or not cp or cp.id != player_id:
            return []

        dice = random.randint(1, 6)
        old_pos = cp.position
        raw_new = old_pos + dice
        passed_start = raw_new >= len(BOARD_TILES)
        new_pos = raw_new % len(BOARD_TILES)

        cp.position = new_pos
        self.last_dice = dice
        self.last_move = {
            "player_id": cp.id,
            "from": old_pos,
            "to": new_pos,
            "dice": dice,
            "passed_start": passed_start,
            "ts": time.time(),
        }

        events: List[Dict[str, Any]] = [
            {"type": "dice_rolled", "player_id": cp.id, "dice": dice, "from": old_pos, "to": new_pos},
            {"type": "sound", "sound": "dice"},
        ]

        prefix = "⏱️ (หมดเวลา ทอยอัตโนมัติ) " if auto else ""
        tile = BOARD_TILES[new_pos]
        self.add_log(f"{prefix}🎲 {cp.name} ทอยได้ {dice} แต้ม → ช่อง {tile['icon']} {tile['name']}", "move")

        if passed_start and new_pos != 0:
            cp.laps += 1
            res = self.apply_score(cp, 30, allow_double=False, allow_shield=False)
            self.add_log(f"⭐ {cp.name} เดินผ่านจุด Health Checkup! รับโบนัส +{res['delta']} คะแนน", "positive")

        self._trigger_tile(cp, tile, events)
        return events

    def _trigger_tile(self, cp: Player, tile: Dict[str, Any], events: List[Dict[str, Any]]) -> None:
        ttype = tile["type"]

        if ttype == "start":
            cp.laps += 1
            res = self.apply_score(cp, tile["points_win"], allow_double=False, allow_shield=False)
            self.add_log(f"⭐ {cp.name} ตกช่อง Health Checkup! รับโบนัส +{res['delta']} คะแนน", "positive")
            self._set_feedback(
                title=f"⭐ Health Checkup! (+{res['delta']} คะแนน)",
                subtitle=f"{cp.name} สุขภาพแข็งแรง ครบรอบรับโบนัสสุขภาพดี!",
                is_success=True,
                delta=res["delta"],
                advance=True,
            )
            events.append({"type": "sound", "sound": "correct"})
            return

        if ttype == "wellness":
            res = self.apply_score(cp, tile["points_win"], allow_double=False, allow_shield=False)
            cp.shield = min(cp.shield + 1, 2)
            self.add_log(f"🍊 {cp.name} แวะ Vitamin Station! รับ +{res['delta']} คะแนน และโล่ภูมิคุ้มกัน 🛡️", "positive")
            self._set_feedback(
                title=f"🍊 Vitamin Station! (+{res['delta']} คะแนน + 🛡️)",
                subtitle=f"{cp.name} ได้รับวิตามินเสริมภูมิคุ้มกันและโล่ป้องกัน 1 ชิ้น!",
                is_success=True,
                delta=res["delta"],
                advance=True,
            )
            events.append({"type": "sound", "sound": "correct"})
            return

        if ttype == "quarantine":
            cp.quarantined = True
            self.add_log(f"🏥 {cp.name} เข้าห้องพักฟื้น Quarantine! เทิร์นหน้าต้องเลือกวิธีออก", "warning")
            self._set_feedback(
                title="🏥 Quarantine! เข้าห้องพักฟื้น",
                subtitle=f"{cp.name} ต้องพักฟื้น! เทิร์นหน้าเลือก: พัก 1 ตา / จ่าย -15 คะแนน / ตอบคำถามกู้ชีพ",
                is_success=False,
                delta=0,
                advance=True,
            )
            events.append({"type": "sound", "sound": "wrong"})
            return

        if ttype == "pharmacy":
            card = dict(random.choice(PHARMACY_CARDS))
            cp.cards_used += 1
            others = [p for p in self.active_players() if p.id != cp.id]

            # If solo test mode and card needs a target, fallback to Vitamin Boost
            if card["needs_target"] and not others:
                card = dict(PHARMACY_CARDS[0])

            self.active_card = card
            events.append({"type": "sound", "sound": "card"})

            if card["needs_target"]:
                self.phase = "pharmacy_target"
                self.phase_timer = TARGET_TIMEOUT
                self.add_log(f"💊 {cp.name} จั่วได้การ์ด {card['title']} — กำลังเลือกเป้าหมาย!", "card")
            else:
                self._resolve_pharmacy_card(cp, card, None, events)
            return

        if ttype == "duel":
            q = self.draw_question("duel", mcq_only=True)
            self.active_question = q
            self.active_question_context = {
                "tile_type": "duel",
                "title": "🚨 Emergency Duel — ทุกคนแย่งกันตอบไว!",
                "points_win": 30,
                "points_other": 10,
                "points_lose": -5,
            }
            self.duel_submissions = {}
            self.duel_started_at = time.time()
            self.phase = "duel"
            self.phase_timer = DUEL_TIMEOUT
            self.add_log(f"🚨 {cp.name} เปิดฉาก Emergency Duel! ทุกคนรีบตอบให้ไวที่สุด!", "duel")
            events.append({"type": "sound", "sound": "alarm"})
            return

        # Question tiles: vocab, grammar, dialogue, virus, boss
        q_cat = ttype
        q = self.draw_question(q_cat, mcq_only=False)
        titles = {
            "vocab": "🩺 Symptom Check — ทายคำศัพท์อาการป่วย",
            "grammar": "✍️ Grammar Clinic — โครงสร้างประโยค ม.3",
            "dialogue": "💬 Doctor's Chat — สนทนาถาม-ตอบอาการป่วย",
            "virus": "🦠 Virus Trap — ตอบถูกหลบไวรัส! ผิดโดนหัก & ถอยหลัง 2 ช่อง",
            "boss": "🚑 Final Checkup Boss — ด่านวัดใจคะแนนสูง!",
        }
        self.active_question = q
        self.active_question_context = {
            "tile_type": ttype,
            "title": titles.get(ttype, tile["name"]),
            "points_win": tile["points_win"],
            "points_lose": tile["points_lose"],
        }
        self.phase = "question"
        self.phase_timer = QUESTION_TIMEOUT
        events.append({"type": "sound", "sound": "question"})

    def handle_pharmacy_target(self, player_id: str, target_id: str) -> List[Dict[str, Any]]:
        cp = self.current_player()
        if self.phase != "pharmacy_target" or not cp or cp.id != player_id or not self.active_card:
            return []

        target = self.players.get(target_id)
        if not target or target.id == cp.id or target.is_spectator:
            others = [p for p in self.active_players() if p.id != cp.id]
            target = others[0] if others else None

        events: List[Dict[str, Any]] = []
        self._resolve_pharmacy_card(cp, self.active_card, target, events)
        return events

    def _resolve_pharmacy_card(
        self,
        cp: Player,
        card: Dict[str, Any],
        target: Optional[Player],
        events: List[Dict[str, Any]],
    ) -> None:
        eff = card["effect"]
        val = card["value"]

        if eff == "bonus":
            res = self.apply_score(cp, val, allow_double=False, allow_shield=False)
            self.add_log(f"💊 {cp.name} ใช้การ์ด {card['title']} รับ +{res['delta']} คะแนน!", "positive")
            self._set_feedback(card["title"], f"{cp.name} รับโบนัส +{res['delta']} คะแนน!", True, res["delta"], True)
            events.append({"type": "sound", "sound": "correct"})

        elif eff == "double_next":
            cp.double_next = True
            self.add_log(f"⚡ {cp.name} ได้รับ Double Dose! ตอบถูกข้อหน้าคะแนนคูณ 2!", "card")
            self._set_feedback(card["title"], f"{cp.name} เปิดใช้งาน x2 สำหรับข้อถัดไป!", True, 0, True)
            events.append({"type": "sound", "sound": "card"})

        elif eff == "shield":
            cp.shield = min(cp.shield + 1, 2)
            self.add_log(f"🛡️ {cp.name} ได้รับ Immunity Shield! กันโดนหักคะแนนได้ 1 ครั้ง", "card")
            self._set_feedback(card["title"], f"{cp.name} ได้รับโล่ป้องกัน 1 ชิ้น!", True, 0, True)
            events.append({"type": "sound", "sound": "card"})

        elif eff == "penalty":
            res = self.apply_score(cp, val, allow_double=False, allow_shield=True)
            if res["blocked_by_shield"]:
                self.add_log(f"🛡️ โล่ป้องกันช่วย {cp.name} รอดจาก {card['title']}!", "card")
                self._set_feedback("🛡️ ป้องกันสำเร็จ!", f"โล่ช่วย {cp.name} รอดจากผลข้างเคียงยา!", True, 0, True)
                events.append({"type": "sound", "sound": "card"})
            else:
                self.add_log(f"😵 {cp.name} เจอ {card['title']} เสีย {res['delta']} คะแนน!", "negative")
                self._set_feedback(card["title"], f"{cp.name} โดนหัก {res['delta']} คะแนน!", False, res["delta"], True)
                events.append({"type": "sound", "sound": "wrong"})

        elif eff == "jump_forward":
            old_pos = cp.position
            raw_new = old_pos + val
            passed_start = raw_new >= len(BOARD_TILES)
            cp.position = raw_new % len(BOARD_TILES)
            res = self.apply_score(cp, 15 + (30 if passed_start else 0), allow_double=False, allow_shield=False)
            if passed_start:
                cp.laps += 1
            self.add_log(f"🏃 {cp.name} วิ่งนำหน้า +{val} ช่อง และได้ +{res['delta']} คะแนน!", "positive")
            self._set_feedback(card["title"], f"{cp.name} พุ่งไปข้างหน้า {val} ช่อง รับ +{res['delta']} คะแนน!", True, res["delta"], True)
            events.append({"type": "sound", "sound": "correct"})

        elif eff == "goto_start":
            cp.position = 0
            cp.laps += 1
            res = self.apply_score(cp, val, allow_double=False, allow_shield=False)
            self.add_log(f"⭐ {cp.name} วาร์ปกลับจุดเริ่มต้น Health Checkup! รับ +{res['delta']} คะแนน", "positive")
            self._set_feedback(card["title"], f"{cp.name} วาร์ปมาจุด Health Checkup รับ +{res['delta']} คะแนน!", True, res["delta"], True)
            events.append({"type": "sound", "sound": "correct"})

        elif eff == "charity":
            res = self.apply_score(cp, val, allow_double=False, allow_shield=False)
            others = [p for p in self.active_players() if p.id != cp.id]
            extra_msg = ""
            if others:
                lowest = min(others, key=lambda p: p.score)
                res_low = self.apply_score(lowest, 15, allow_double=False, allow_shield=False)
                extra_msg = f" และ {lowest.name} ได้กำลังใจ +{res_low['delta']} คะแนน!"
            self.add_log(f"💝 {cp.name} ใช้การ์ด Caring Classmate (+{res['delta']}){extra_msg}", "positive")
            self._set_feedback(card["title"], f"{cp.name} ได้ +{res['delta']} คะแนน{extra_msg}", True, res["delta"], True)
            events.append({"type": "sound", "sound": "correct"})

        elif eff == "attack" and target:
            res = self.apply_score(target, val, allow_double=False, allow_shield=True)
            if res["blocked_by_shield"]:
                self.add_log(f"🛡️ {target.name} ใช้โล่ป้องกันหวัดจาก {cp.name} ได้สำเร็จ!", "card")
                self._set_feedback("🛡️ โล่ทำงาน!", f"{target.name} ป้องกันการ์ด {card['title']} ของ {cp.name} ไว้ได้!", True, 0, True)
            else:
                self.add_log(f"🤧 {cp.name} แพร่หวัดใส่ {target.name}! ({res['delta']} คะแนน)", "negative")
                self._set_feedback(card["title"], f"{target.name} ติดหวัด เสีย {res['delta']} คะแนน!", True, res["delta"], True)
            events.append({"type": "sound", "sound": "card"})

        elif eff == "steal" and target:
            res_t = self.apply_score(target, -val, allow_double=False, allow_shield=True)
            if res_t["blocked_by_shield"]:
                self.add_log(f"🛡️ {target.name} ใช้โล่กันการดึงคะแนนจาก {cp.name} ได้!", "card")
                self._set_feedback("🛡️ ป้องกันสำเร็จ!", f"{target.name} กันการ์ด {card['title']} ไว้ได้!", True, 0, True)
            else:
                gain = abs(res_t["delta"])
                cp.score += gain
                self.add_log(f"💉 {cp.name} ดึงคะแนนสุขภาพ +{gain} จาก {target.name}!", "card")
                self._set_feedback(card["title"], f"{cp.name} ได้ +{gain} คะแนน จาก {target.name} ({res_t['delta']})!", True, gain, True)
            events.append({"type": "sound", "sound": "card"})

        elif eff == "swap" and target:
            cp.position, target.position = target.position, cp.position
            res = self.apply_score(cp, val, allow_double=False, allow_shield=False)
            self.add_log(f"🚑 {cp.name} สลับตำแหน่งบนกระดานกับ {target.name} และรับ +{res['delta']} คะแนน!", "card")
            self._set_feedback(card["title"], f"{cp.name} สลับช่องกับ {target.name} พร้อมโบนัส +{res['delta']} คะแนน!", True, res["delta"], True)
            events.append({"type": "sound", "sound": "card"})

        self.active_card = None

    def handle_submit_answer(self, player_id: str, answer: str, timed_out: bool = False) -> List[Dict[str, Any]]:
        if self.phase == "duel":
            return self._handle_duel_answer(player_id, answer)

        cp = self.current_player()
        if self.phase != "question" or not cp or cp.id != player_id or not self.active_question or not self.active_question_context:
            return []

        q = self.active_question
        ctx = self.active_question_context
        normalized_ans = " ".join(answer.strip().split())
        expected = " ".join(q["answer"].strip().split())
        is_correct = (not timed_out) and (normalized_ans.lower() == expected.lower())

        events: List[Dict[str, Any]] = []
        ttype = ctx["tile_type"]

        if is_correct:
            cp.correct_count += 1
            cp.streak += 1
            cp.best_streak = max(cp.best_streak, cp.streak)
            res = self.apply_score(cp, ctx["points_win"], allow_double=True, allow_shield=False)
            double_txt = " (x2 Double Dose!)" if res["used_double"] else ""
            fever_txt = " 🔥Fever x2!" if res["fever_mult"] > 1 else ""

            if ttype == "quarantine_rescue":
                cp.quarantined = False
                self.add_log(f"✅ {cp.name} ตอบกู้ชีพถูก! +{res['delta']} คะแนน ออกจากห้องพักฟื้นและทอยเต๋าต่อได้เลย!", "positive")
                self._set_feedback(
                    title=f"✅ กู้ชีพสำเร็จ! (+{res['delta']} คะแนน)",
                    subtitle=f"{cp.name} ออกจากห้องพักฟื้นแล้ว ทอยลูกเต๋าได้เลย!",
                    is_success=True,
                    delta=res["delta"],
                    advance=False,
                    explanation=q["explanation"],
                    correct_answer=q["answer"],
                    speak_text=q.get("speak_text", q["answer"]),
                )
            else:
                self.add_log(f"✅ {cp.name} ตอบถูก! +{res['delta']} คะแนน{double_txt}{fever_txt}", "positive")
                self._set_feedback(
                    title=f"✅ ถูกต้อง! +{res['delta']} คะแนน{double_txt}{fever_txt}",
                    subtitle=f"คำตอบ: {q['answer']}",
                    is_success=True,
                    delta=res["delta"],
                    advance=True,
                    explanation=q["explanation"],
                    correct_answer=q["answer"],
                    speak_text=q.get("speak_text", q["answer"]),
                )
            events.append({"type": "sound", "sound": "correct"})
        else:
            cp.wrong_count += 1
            cp.streak = 0
            self.record_mistake(q)
            res = self.apply_score(cp, ctx["points_lose"], allow_double=False, allow_shield=True)
            reason = "⏱️ หมดเวลา!" if timed_out else "❌ ยังไม่ถูก!"
            extra = ""

            if ttype == "virus" and not res["blocked_by_shield"]:
                cp.position = (cp.position - 2) % len(BOARD_TILES)
                extra = " และโดนไวรัสผลักถอยหลัง 2 ช่อง!"
            elif ttype == "quarantine_rescue":
                cp.quarantined = False
                extra = " (พักฟื้นต่อจนจบเทิร์นนี้)"

            if res["blocked_by_shield"]:
                self.add_log(f"🛡️ {cp.name} ตอบพลาด แต่โล่ป้องกันช่วยกันการโดนหักคะแนนไว้ได้!", "card")
                delta_text = "🛡️ โล่ป้องกัน 0 คะแนน"
            else:
                self.add_log(f"❌ {cp.name} {reason} {res['delta']} คะแนน{extra}", "negative")
                delta_text = f"{res['delta']} คะแนน{extra}"

            self._set_feedback(
                title=f"{reason} ({delta_text})",
                subtitle=f"เฉลยที่ถูกต้อง: {q['answer']}",
                is_success=False,
                delta=res["delta"],
                advance=True,
                explanation=q["explanation"],
                correct_answer=q["answer"],
                speak_text=q.get("speak_text", q["answer"]),
            )
            events.append({"type": "sound", "sound": "wrong"})

        return events

    def _handle_duel_answer(self, player_id: str, answer: str) -> List[Dict[str, Any]]:
        player = self.players.get(player_id)
        if not player or player.is_spectator or player_id in self.duel_submissions or not self.active_question:
            return []

        q = self.active_question
        is_correct = answer.strip().lower() == q["answer"].strip().lower()
        elapsed = round(time.time() - self.duel_started_at, 2)
        self.duel_submissions[player_id] = {
            "player_id": player_id,
            "name": player.name,
            "answer": answer,
            "correct": is_correct,
            "elapsed": elapsed,
        }

        connected_active = [p for p in self.active_players() if p.connected]
        if all(p.id in self.duel_submissions for p in connected_active):
            return self.resolve_duel()
        return [{"type": "sound", "sound": "step"}]

    def resolve_duel(self) -> List[Dict[str, Any]]:
        if self.phase != "duel" or not self.active_question:
            return []

        q = self.active_question
        correct_subs = sorted(
            [s for s in self.duel_submissions.values() if s["correct"]],
            key=lambda s: s["elapsed"],
        )
        wrong_subs = [s for s in self.duel_submissions.values() if not s["correct"]]

        lines: List[str] = []
        fastest_name = None

        for idx, sub in enumerate(correct_subs):
            p = self.players.get(sub["player_id"])
            if not p:
                continue
            p.correct_count += 1
            p.streak += 1
            p.best_streak = max(p.best_streak, p.streak)
            raw_pts = 30 if idx == 0 else 10
            res = self.apply_score(p, raw_pts, allow_double=(idx == 0), allow_shield=False)
            if idx == 0:
                p.duel_wins += 1
                fastest_name = p.name
                lines.append(f"🥇 {p.name} เร็วสุด ({sub['elapsed']}s) +{res['delta']}")
            else:
                lines.append(f"✅ {p.name} ({sub['elapsed']}s) +{res['delta']}")

        for sub in wrong_subs:
            p = self.players.get(sub["player_id"])
            if not p:
                continue
            p.wrong_count += 1
            p.streak = 0
            self.record_mistake(q)
            res = self.apply_score(p, -5, allow_double=False, allow_shield=True)
            lines.append(f"❌ {p.name} ({'🛡️ กันไว้ได้' if res['blocked_by_shield'] else res['delta']})")

        if not lines:
            self.record_mistake(q)
            lines.append("ไม่มีใครตอบทันเวลา!")

        summary_line = " | ".join(lines)
        self.add_log(f"🚨 ผล Emergency Duel: {summary_line}", "duel")
        self._set_feedback(
            title=f"🚨 จบการดวล! {f'ผู้ชนะไวสุด: {fastest_name}' if fastest_name else 'ไม่มีผู้ชนะรอบนี้'}",
            subtitle=summary_line,
            is_success=bool(fastest_name),
            delta=30 * self.score_multiplier() if fastest_name else 0,
            advance=True,
            explanation=q["explanation"],
            correct_answer=q["answer"],
            speak_text=q.get("speak_text", q["answer"]),
        )
        return [{"type": "sound", "sound": "correct" if fastest_name else "wrong"}]

    def _set_feedback(
        self,
        title: str,
        subtitle: str,
        is_success: bool,
        delta: int,
        advance: bool,
        explanation: Optional[str] = None,
        correct_answer: Optional[str] = None,
        speak_text: Optional[str] = None,
    ) -> None:
        self.phase = "feedback"
        self.phase_timer = FEEDBACK_DURATION
        self.advance_after_feedback = advance
        self.feedback_data = {
            "id": uuid.uuid4().hex[:8],
            "title": title,
            "subtitle": subtitle,
            "is_success": is_success,
            "delta": delta,
            "explanation": explanation,
            "correct_answer": correct_answer,
            "speak_text": speak_text,
        }

    def continue_from_feedback(self, player_id: str) -> List[Dict[str, Any]]:
        if self.phase != "feedback":
            return []
        cp = self.current_player()
        if player_id != self.host_id and (not cp or cp.id != player_id):
            return []
        self._finish_feedback()
        return []

    def _finish_feedback(self) -> None:
        if self.advance_after_feedback:
            self._advance_turn()
        else:
            # e.g., rescued from quarantine — same player rolls now!
            self.feedback_data = None
            self.active_question = None
            self.active_question_context = None
            self.phase = "rolling"
            self.phase_timer = ROLL_TIMEOUT

    def finish_game(self, reason: str = "หมดเวลา 30 นาที!") -> List[Dict[str, Any]]:
        self.phase = "finished"
        self.paused = False
        self.active_question = None
        self.active_card = None
        self.feedback_data = None
        self.add_log(f"🏁 จบเกมแล้ว! ({reason})", "system")
        return [{"type": "sound", "sound": "victory"}]

    def tick(self) -> List[Dict[str, Any]]:
        """Called once per second while room is active."""
        if self.phase in ("lobby", "finished") or self.paused:
            return []

        events: List[Dict[str, Any]] = []

        # Main 30-minute countdown
        if self.remaining_seconds > 0:
            self.remaining_seconds -= 1

        if not self.fever_time and self.remaining_seconds <= self.fever_threshold() and self.remaining_seconds > 0:
            self.fever_time = True
            self.add_log("🔥 FEVER TIME! ช่วงท้ายเกม คะแนน + และ - คูณ 2 เท่าทุกช่อง!", "fever")
            events.append({"type": "fever_started"})
            events.append({"type": "sound", "sound": "alarm"})

        if self.remaining_seconds <= 0:
            events.extend(self.finish_game("ครบกำหนดเวลาแข่งขันแล้ว!"))
            return events

        # Phase timer countdown
        if self.phase_timer > 0:
            self.phase_timer -= 1

        if self.phase_timer <= 0:
            cp = self.current_player()
            if self.phase == "rolling" and cp:
                events.extend(self.handle_roll_dice(cp.id, auto=True))
            elif self.phase == "quarantine_choice" and cp:
                events.extend(self.handle_quarantine_choice(cp.id, "skip"))
            elif self.phase == "question" and cp:
                events.extend(self.handle_submit_answer(cp.id, "", timed_out=True))
            elif self.phase == "pharmacy_target" and cp:
                others = [p for p in self.active_players() if p.id != cp.id]
                if others:
                    events.extend(self.handle_pharmacy_target(cp.id, random.choice(others).id))
                else:
                    self._advance_turn()
            elif self.phase == "duel":
                events.extend(self.resolve_duel())
            elif self.phase == "feedback":
                self._finish_feedback()

        return events

    def build_summary(self) -> Dict[str, Any]:
        ranked = sorted(
            self.active_players(),
            key=lambda p: (p.score, p.correct_count, -p.wrong_count),
            reverse=True,
        )
        awards: List[Dict[str, str]] = []
        if ranked:
            best_acc = max(ranked, key=lambda p: (p.correct_count, -p.wrong_count))
            if best_acc.correct_count > 0:
                awards.append({"badge": "🎓 Grammar & Vocab Master", "winner": best_acc.name, "detail": f"ตอบถูก {best_acc.correct_count} ข้อ"})
            best_duel = max(ranked, key=lambda p: p.duel_wins)
            if best_duel.duel_wins > 0:
                awards.append({"badge": "⚡ Speed Doctor", "winner": best_duel.name, "detail": f"ชนะดวลไว {best_duel.duel_wins} ครั้ง"})
            best_streak = max(ranked, key=lambda p: p.best_streak)
            if best_streak.best_streak >= 2:
                awards.append({"badge": "🔥 Hot Streak", "winner": best_streak.name, "detail": f"ตอบถูกติดกัน {best_streak.best_streak} ข้อ"})

        mistakes = sorted(self.mistake_tracker.values(), key=lambda m: m["misses"], reverse=True)[:8]
        return {
            "rankings": [p.to_dict() for p in ranked],
            "awards": awards,
            "top_mistakes": mistakes,
        }

    def to_public_state(self, viewer_id: Optional[str] = None) -> Dict[str, Any]:
        cp = self.current_player()
        safe_question = None
        if self.active_question and self.phase in ("question", "duel"):
            # Only expose speak_text during active question when it is an English clue (does not spoil answer)
            q_id = self.active_question["id"]
            clue_speak = (
                self.active_question.get("speak_text", "")
                if q_id.startswith("v") and int(q_id[1:]) >= 13
                else ""
            )
            safe_question = {
                "id": q_id,
                "category": self.active_question["category"],
                "format": self.active_question["format"],
                "emoji": self.active_question.get("emoji", "🩺"),
                "prompt": self.active_question["prompt"],
                "speak_text": clue_speak,
                "options": self.active_question.get("options"),
                "words": self.active_question.get("words"),
                "topic_tag": self.active_question.get("topic_tag", ""),
            }

        spectators = [p.to_dict() for p in self.players.values() if p.is_spectator]
        ranked_players = sorted(self.active_players(), key=lambda p: (p.score, p.correct_count), reverse=True)

        return {
            "code": self.code,
            "host_id": self.host_id,
            "phase": self.phase,
            "paused": self.paused,
            "fever_time": self.fever_time,
            "fever_threshold": self.fever_threshold(),
            "duration_seconds": self.duration_seconds,
            "remaining_seconds": self.remaining_seconds,
            "phase_timer": self.phase_timer,
            "round_number": self.round_number,
            "max_players": MAX_PLAYERS,
            "current_player_id": cp.id if cp else None,
            "players": [p.to_dict() for p in self.active_players()],
            "leaderboard": [p.to_dict() for p in ranked_players],
            "spectators": spectators,
            "last_dice": self.last_dice,
            "last_move": self.last_move,
            "active_question": safe_question,
            "active_question_context": self.active_question_context,
            "active_card": self.active_card,
            "duel_submitted_ids": list(self.duel_submissions.keys()),
            "feedback": self.feedback_data,
            "logs": self.logs[-15:],
            "summary": self.build_summary() if self.phase == "finished" else None,
            "board_tiles": BOARD_TILES,
            "avatars": AVATARS,
            "vocab_reference": VOCAB_REFERENCE,
            "viewer_id": viewer_id,
        }


class GameManager:
    def __init__(self) -> None:
        self.rooms: Dict[str, Room] = {}

    def create_room(
        self,
        host_name: str,
        avatar_id: Optional[str] = None,
        duration_minutes: int = 30,
        host_as_spectator: bool = False,
    ) -> tuple[Room, Player]:
        name = (host_name or "Teacher").strip()[:20] or "Teacher"
        duration_minutes = max(1, min(60, int(duration_minutes)))
        code = _generate_room_code(set(self.rooms.keys()))
        pid = uuid.uuid4().hex[:10]
        token = uuid.uuid4().hex

        room = Room(
            code=code,
            host_id=pid,
            duration_seconds=duration_minutes * 60,
            remaining_seconds=duration_minutes * 60,
        )
        chosen_avatar = room.pick_avatar(avatar_id)
        player = Player(
            id=pid,
            token=token,
            name=name,
            avatar_id=chosen_avatar,
            is_host=True,
            is_spectator=bool(host_as_spectator),
        )
        room.players[pid] = player
        if not host_as_spectator:
            room.turn_order.append(pid)
        room.add_log(f"🏥 {name} สร้างห้อง {code} (เวลา {duration_minutes} นาที)", "system")
        self.rooms[code] = room
        return room, player

    def join_room(
        self,
        code: str,
        name: str,
        avatar_id: Optional[str] = None,
        token: Optional[str] = None,
    ) -> tuple[Room, Player]:
        clean_code = (code or "").strip().upper()
        room = self.rooms.get(clean_code)
        if not room:
            raise ValueError(f"ไม่พบห้องรหัส '{clean_code}' กรุณาตรวจสอบรหัสห้องอีกครั้ง")

        # Reconnect via saved token
        if token:
            for existing in room.players.values():
                if existing.token == token:
                    existing.connected = True
                    room.last_activity = time.time()
                    return room, existing

        if room.phase != "lobby":
            raise ValueError("เกมในห้องนี้เริ่มไปแล้ว ไม่สามารถเข้ากลางคันได้")

        if len(room.active_players()) >= MAX_PLAYERS:
            raise ValueError(f"ห้องเต็มแล้ว (รองรับผู้เล่นสูงสุด {MAX_PLAYERS} คน)")

        clean_name = (name or "").strip()[:20]
        if not clean_name:
            raise ValueError("กรุณากรอกชื่อผู้เล่น")

        # Prevent exact duplicate name
        existing_names = {p.name.lower() for p in room.players.values()}
        if clean_name.lower() in existing_names:
            clean_name = f"{clean_name[:17]}_{random.randint(10, 99)}"

        pid = uuid.uuid4().hex[:10]
        new_token = uuid.uuid4().hex
        chosen_avatar = room.pick_avatar(avatar_id)
        player = Player(
            id=pid,
            token=new_token,
            name=clean_name,
            avatar_id=chosen_avatar,
            is_host=False,
            is_spectator=False,
        )
        room.players[pid] = player
        room.turn_order.append(pid)
        room.last_activity = time.time()
        room.add_log(f"👋 {clean_name} เข้าร่วมห้องแล้ว ({len(room.active_players())}/{MAX_PLAYERS})", "info")
        return room, player

    def cleanup_stale_rooms(self) -> None:
        now = time.time()
        stale = [c for c, r in self.rooms.items() if now - r.last_activity > 6 * 3600]
        for c in stale:
            del self.rooms[c]
