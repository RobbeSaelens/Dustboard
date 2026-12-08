import time

from dustboard import auth


def test_code_hash_roundtrip():
    stored = auth.hash_code("correct horse")
    assert auth.verify_code("correct horse", stored)
    assert not auth.verify_code("wrong", stored)
    assert not auth.verify_code("", stored)
    assert not auth.verify_code("x", None)
    assert "correct" not in str(stored)


def test_code_strength():
    assert auth.check_code_strength("short") is not None
    assert auth.check_code_strength("aaaaaaaaaa") is not None
    assert auth.check_code_strength("a decent code") is None


def test_cookie_signature_and_expiry():
    cookie = auth.make_cookie("secret")
    assert auth.cookie_valid("secret", cookie)
    assert not auth.cookie_valid("other-secret", cookie)       # changing the code logs everyone out
    assert not auth.cookie_valid("secret", cookie + "0")
    assert not auth.cookie_valid("secret", "garbage")
    assert not auth.cookie_valid("", cookie)
    assert not auth.cookie_valid("secret", cookie, now=time.time() + auth.SESSION_SECONDS + 10)


def test_rate_limiter_window():
    rl = auth.RateLimiter(limit=3, window=60)
    t = 1000.0
    for _ in range(3):
        rl.fail("ip", now=t)
    assert rl.blocked("ip", now=t + 1)
    assert not rl.blocked("other", now=t + 1)
    assert not rl.blocked("ip", now=t + 61)
    rl.fail("ip", now=t + 62)
    rl.reset("ip")
    assert not rl.blocked("ip", now=t + 62)


def test_rotate_hook_token_only_when_one_is_set():
    from dustboard.auth import rotate_hook_token

    cfg = {"features": {"hooks": {"token": "old"}}}
    assert rotate_hook_token(cfg) is True and cfg["features"]["hooks"]["token"] not in ("old", "")
    assert rotate_hook_token({"features": {}}) is False and rotate_hook_token({}) is False


def test_rotating_the_client_address_does_not_get_unlimited_guesses():
    lim = auth.RateLimiter(limit=3, window=60, total_limit=10)
    now = 1000.0
    for i in range(10):                                   # a different "address" for every guess
        assert not lim.blocked(f"10.0.0.{i}", now)
        lim.fail(f"10.0.0.{i}", now)
    assert lim.blocked("10.0.0.99", now)                  # a fresh address is refused too while the total is used up
    assert not lim.blocked("10.0.0.99", now + 61)         # and it recovers when the window passes


def test_a_correct_code_does_not_clear_the_total():
    lim = auth.RateLimiter(limit=3, window=60, total_limit=4)
    for i in range(4):
        lim.fail(f"a{i}", 1000.0)
    lim.reset("a0")
    assert lim.blocked("someone", 1000.0)


def test_limiter_does_not_store_keys_it_only_looks_up_or_that_have_expired():
    lim = auth.RateLimiter(limit=3, window=60)
    for i in range(1000):
        assert lim.blocked(f"unseen-{i}", now=100.0) is False
    assert lim._fails == {}                                   # asking costs no memory
    lim.fail("a", now=100.0)
    assert "a" in lim._fails
    assert lim.blocked("a", now=500.0) is False and "a" not in lim._fails   # expired entries are dropped
