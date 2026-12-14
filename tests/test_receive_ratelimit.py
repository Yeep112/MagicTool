"""v0.64.0：收更新等雲端測試時，GitHub 查詢次數用完（403 rate limit）→ 等到恢復；借用這台電腦已登入的帳號（yeep-core ghauth）。"""
import email.message
import json
import urllib.error
from unittest import mock

from magic import updater as U
from magic.yeep_core import ghauth


def limited(reset):
    h = email.message.Message()
    h["X-RateLimit-Remaining"] = "0"
    h["X-RateLimit-Reset"] = str(int(reset))
    return urllib.error.HTTPError("u", 403, "rate limit exceeded", h, None)


def test_ci_status_rate_limit():
    with mock.patch.object(U, "_api", side_effect=limited(1797222000)):
        st, msg = U.ci_status("o/r", "abc")
    assert st == "ratelimit" and "恢復" in msg
    assert U._RATE["reset"] == 1797222000


def test_wait_cloud_waits_until_reset():
    now = [1000.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s
    seq = iter([("ratelimit", "GitHub 每小時的查詢次數用完了，12:45 恢復"), ("running", "還剩 Windows"),
                ("success", "全部通過")])
    U._RATE["reset"] = 1000 + 600
    st, msg, sha = U.wait_cloud("o/r", "abc", log=lambda *a: None, ci=lambda r, s: next(seq), sleep=sleep,
                                clock=lambda: now[0], progress=lambda *a, **k: None, timeout=900, interval=30)
    assert st == "success"
    assert slept[0] >= 600                     # 等到恢復


def test_wait_cloud_gives_up_if_reset_too_far():
    U._RATE["reset"] = 1000 + 3 * 3600
    st, msg, _ = U.wait_cloud("o/r", "abc", log=lambda *a: None, first=("ratelimit", "x"),
                              ci=lambda r, s: ("ratelimit", "x"), sleep=lambda s: None, clock=lambda: 1000.0,
                              progress=lambda *a, **k: None, timeout=900, interval=30)
    assert st == "ratelimit"


def test_api_uses_login_and_drops_it_on_401():
    seen = []

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"check_runs": []}).encode()

    def urlopen(req, timeout=10):
        seen.append(req.get_header("Authorization"))
        if req.get_header("Authorization"):
            h = email.message.Message()
            raise urllib.error.HTTPError("u", 401, "bad credentials", h, None)
        return R()
    with mock.patch.object(ghauth, "token", return_value="tok"), mock.patch.object(ghauth, "forget") as fg, \
            mock.patch.object(U.urllib.request, "urlopen", side_effect=urlopen):
        assert U.ci_status("o/r", "abc")[0] == "none"
    assert seen == ["Bearer tok", None]
    fg.assert_called_once()
