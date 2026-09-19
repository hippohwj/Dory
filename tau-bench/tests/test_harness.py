from premise_cc.evaluate import evaluate_premise, metrics


def test_good_semantic_premise():
    premise = """
    SELECT
      EXISTS (
        SELECT 1 FROM flights f
        WHERE f.flight_id='F0800'
          AND f.available=1
          AND f.seats>0
          AND f.price<=500
      )
      AND NOT EXISTS (
        SELECT 1 FROM flights f
        WHERE f.available=1
          AND f.seats>0
          AND f.price<=500
          AND f.departure_minutes < (SELECT departure_minutes FROM flights WHERE flight_id='F0800')
      )
    """
    m = metrics(evaluate_premise(premise))
    assert m['unsafe_accepts'] == 0
    assert m['false_rejects'] == 0


def test_too_weak_premise_misses_earlier_flight():
    premise = "SELECT available=1 AND price<=500 FROM flights WHERE flight_id='F0800'"
    m = metrics(evaluate_premise(premise))
    assert m['unsafe_accepts'] >= 1


def test_too_strong_snapshot_style_premise_false_rejects():
    premise = "SELECT seats=20 FROM flights WHERE flight_id='F0800'"
    m = metrics(evaluate_premise(premise))
    assert m['false_rejects'] >= 1
