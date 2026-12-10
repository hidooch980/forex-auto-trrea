from src.guards import GuardInput, permit_signal

def test_permit_when_all_clear():
    g=GuardInput(.8,True,True,.001,False,True,True)
    assert permit_signal(g)["allowed"]

def test_emergency_stop_blocks():
    g=GuardInput(.99,True,True,0,True,True,True)
    r=permit_signal(g)
    assert not r["allowed"] and "emergency_stop" in r["reasons"]

def test_news_blocks():
    g=GuardInput(.9,True,False,0,False,True,True)
    assert not permit_signal(g)["allowed"]


def test_invalid_boolean_confidence_fails_closed():
    g=GuardInput(True,True,True,0.0,False,True,True)
    result=permit_signal(g)
    assert not result["allowed"]
    assert "invalid_confidence" in result["reasons"]


def test_non_finite_daily_loss_fails_closed():
    g=GuardInput(0.9,True,True,float("nan"),False,True,True)
    result=permit_signal(g)
    assert not result["allowed"]
    assert "invalid_daily_loss_fraction" in result["reasons"]


def test_invalid_guard_flag_type_fails_closed():
    g=GuardInput(0.9,1,True,0.0,False,True,True)
    result=permit_signal(g)
    assert not result["allowed"]
    assert "invalid_spread_ok_type" in result["reasons"]


def test_invalid_threshold_fails_closed():
    g=GuardInput(0.9,True,True,0.0,False,True,True)
    result=permit_signal(g,threshold=float("nan"))
    assert not result["allowed"]
    assert "invalid_confidence_threshold" in result["reasons"]
