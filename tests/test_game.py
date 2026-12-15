"""
End-to-end automated tests for Health Quest: What's the Matter?
Tests curriculum coverage, max 6-player room limits, WebSocket real-time sync,
scoring (+/-), Fever Time x2, Pharmacy cards, Emergency Duel, Quarantine, and summary.
"""

from fastapi.testclient import TestClient

from server.game_data import BOARD_TILES, PHARMACY_CARDS, QUESTIONS, VOCAB_REFERENCE
from server.game_engine import MAX_PLAYERS, GameManager
from server.main import app, manager


def test_curriculum_coverage():
    expected_vocab = {
        "headache", "stomachache", "toothache", "backache", "earache",
        "fever", "cough", "sore throat", "runny nose", "cold", "dizzy", "rash",
    }
    ref_words = {v["word"] for v in VOCAB_REFERENCE}
    assert ref_words == expected_vocab
    assert len(BOARD_TILES) == 24

    all_text = " ".join(
        f"{q['prompt']} {q['answer']} {q['explanation']}".lower()
        for q in QUESTIONS
    )
    for w in expected_vocab:
        assert w in all_text, f"Missing vocabulary word in questions: {w}"

    assert "what's the matter" in all_text
    assert "what's wrong" in all_text
    assert "are you okay" in all_text
    assert "feels sick" in all_text
    assert "feel dizzy" in all_text
    assert any(q["format"] == "scramble" for q in QUESTIONS)
    assert len(PHARMACY_CARDS) >= 8


def test_mcq_option_shuffling():
    # 1. Static bank has balanced A/B/C/D slots (13 each out of 52 MCQs)
    slot_counts = [0, 0, 0, 0]
    for q in QUESTIONS:
        if q["format"] == "mcq":
            assert q["answer"] in q["options"], f"Answer missing from options in {q['id']}"
            slot_counts[q["options"].index(q["answer"])] += 1
    assert slot_counts == [13, 13, 13, 13], f"Unbalanced static slots: {slot_counts}"

    # 2. Runtime draw_question shuffles options and avoids back-to-back identical correct slots
    gm = GameManager()
    room, _ = gm.create_room("Tester", duration_minutes=30)
    prev_slot = None
    seen_slots = set()
    for _ in range(30):
        q = room.draw_question("duel", mcq_only=True)
        slot = q["options"].index(q["answer"])
        seen_slots.add(slot)
        assert slot != prev_slot, "Consecutive MCQ questions landed on the exact same answer slot!"
        prev_slot = slot
    assert len(seen_slots) == 4, f"Expected all 4 slots A/B/C/D to appear, got {seen_slots}"


def test_room_max_6_players_and_spectator_mode():
    gm = GameManager()
    room, host = gm.create_room("Teacher", duration_minutes=30, host_as_spectator=True)
    assert room.duration_seconds == 1800
    assert len(room.active_players()) == 0
    assert host.is_spectator is True

    for i in range(MAX_PLAYERS):
        _, p = gm.join_room(room.code, f"Student{i + 1}")
        assert not p.is_spectator

    assert len(room.active_players()) == 6

    # 7th player must be rejected
    try:
        gm.join_room(room.code, "Student7")
        assert False, "Expected ValueError when 7th player tries to join"
    except ValueError as exc:
        assert "เต็ม" in str(exc)


def test_scoring_fever_time_shield_and_duel():
    gm = GameManager()
    room, p1 = gm.create_room("Alice", duration_minutes=30, host_as_spectator=False)
    _, p2 = gm.join_room(room.code, "Bob")
    room.start_game()
    room.turn_order = [p1.id, p2.id]
    room.current_turn_index = 0

    # Trigger Fever Time at 300s remaining
    room.remaining_seconds = 301
    events = room.tick()
    assert room.fever_time is True
    assert any(e.get("type") == "fever_started" for e in events)

    # Double Dose + Fever Time => 2x * 2x = 4x on positive score!
    p1.double_next = True
    res = room.apply_score(p1, 20, allow_double=True, allow_shield=False)
    assert res["delta"] == 80
    assert p1.score == 80
    assert p1.double_next is False

    # Shield blocks negative penalty
    p2.shield = 1
    res2 = room.apply_score(p2, -15, allow_double=False, allow_shield=True)
    assert res2["blocked_by_shield"] is True
    assert res2["delta"] == 0
    assert p2.shield == 0

    # Emergency Duel test
    room._trigger_tile(p1, BOARD_TILES[9], [])
    assert room.phase == "duel"
    correct_ans = room.active_question["answer"]
    wrong_ans = next(o for o in room.active_question["options"] if o != correct_ans)

    room.handle_submit_answer(p1.id, correct_ans)
    room.handle_submit_answer(p2.id, wrong_ans)
    # Both connected players submitted -> resolves immediately to feedback
    assert room.phase == "feedback"
    # p1 was fastest (+30 * 2 fever = +60 -> 140), p2 wrong (-5 * 2 fever = -10)
    assert p1.score == 140
    assert p2.score == -10
    assert p1.duel_wins == 1
    assert len(room.mistake_tracker) == 1


def test_quarantine_and_summary():
    gm = GameManager()
    room, p1 = gm.create_room("Mint", duration_minutes=30)
    _, p2 = gm.join_room(room.code, "Poom")
    room.start_game()
    room.turn_order = [p1.id, p2.id]
    room.current_turn_index = 0

    # Land on quarantine
    p1.quarantined = True
    room._begin_current_turn()
    assert room.phase == "quarantine_choice"

    # Choose rescue quiz and answer correctly -> unquarantined and gets to roll!
    room.handle_quarantine_choice(p1.id, "rescue")
    assert room.phase == "question"
    ans = room.active_question["answer"]
    room.handle_submit_answer(p1.id, ans)
    assert room.phase == "feedback"
    assert p1.quarantined is False
    assert p1.score == 15

    # Continue from feedback -> stays p1's turn to roll!
    room.continue_from_feedback(p1.id)
    assert room.phase == "rolling"
    assert room.current_player().id == p1.id

    # Finish game & check summary
    room.finish_game("Test finish")
    summary = room.build_summary()
    assert summary["rankings"][0]["name"] == "Mint"
    assert summary["rankings"][0]["score"] == 15


def test_http_and_websocket_multiplayer_flow():
    manager.rooms.clear()
    with TestClient(app) as client:
        # Static & meta endpoints
        assert client.get("/").status_code == 200
        assert client.get("/static/css/style.css").status_code == 200
        assert client.get("/static/js/app.js").status_code == 200
        assert client.get("/static/js/audio.js").status_code == 200
        meta = client.get("/api/meta").json()
        assert len(meta["avatars"]) == 6
        assert len(meta["vocab_reference"]) == 12

        # Create room & join 2nd player
        r1 = client.post("/api/rooms", json={"name": "HostA", "duration_minutes": 30})
        assert r1.status_code == 200
        d1 = r1.json()
        code = d1["code"]

        r2 = client.post("/api/rooms/join", json={"code": code, "name": "GuestB"})
        assert r2.status_code == 200
        d2 = r2.json()

        with client.websocket_connect(f"/ws/{code}/{d1['player_id']}?token={d1['token']}") as ws1:
            msg1 = ws1.receive_json()
            assert msg1["type"] == "state"
            assert msg1["state"]["phase"] == "lobby"

            with client.websocket_connect(f"/ws/{code}/{d2['player_id']}?token={d2['token']}") as ws2:
                _ = ws2.receive_json()
                _ = ws1.receive_json()  # broadcast from ws2 connect

                # Host starts game
                ws1.send_json({"action": "start_game"})
                s1 = ws1.receive_json()
                s2 = ws2.receive_json()
                assert s1["state"]["phase"] == "rolling"
                assert s2["state"]["phase"] == "rolling"
                assert s1["state"]["remaining_seconds"] == 1800

                # Active player rolls dice
                current_id = s1["state"]["current_player_id"]
                active_ws = ws1 if current_id == d1["player_id"] else ws2
                active_ws.send_json({"action": "roll_dice"})

                r_state1 = ws1.receive_json()
                r_state2 = ws2.receive_json()
                assert r_state1["state"]["last_dice"] in range(1, 7)
                assert r_state2["state"]["last_dice"] == r_state1["state"]["last_dice"]

                # Host ends game cleanly
                ws1.send_json({"action": "end_game"})
                end1 = ws1.receive_json()
                assert end1["state"]["phase"] == "finished"
                assert end1["state"]["summary"] is not None


if __name__ == "__main__":
    test_curriculum_coverage()
    test_mcq_option_shuffling()
    test_room_max_6_players_and_spectator_mode()
    test_scoring_fever_time_shield_and_duel()
    test_quarantine_and_summary()
    test_http_and_websocket_multiplayer_flow()
    print("ALL TESTS PASSED SUCCESSFULLY!")
