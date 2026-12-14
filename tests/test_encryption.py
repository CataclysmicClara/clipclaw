import base64

import pytest

from clipclaw import feedback, reportcrypto, reportkeys


@pytest.fixture
def keys(monkeypatch):
    priv, pub = reportcrypto.generate_keypair()
    monkeypatch.setattr(feedback, "REPORT_PUBLIC_KEY", pub)
    return priv, pub


def test_round_trip(keys):
    priv, pub = keys
    armored = reportcrypto.encrypt("hello ünïcode", pub)
    assert armored.startswith(f"-----BEGIN CLIPCLAW REPORT v1 {reportcrypto.key_id(pub)}-----")
    assert "hello" not in armored
    assert reportcrypto.decrypt(armored, [priv]) == "hello ünïcode"


def test_same_text_encrypts_differently(keys):
    _, pub = keys
    assert reportcrypto.encrypt("same", pub) != reportcrypto.encrypt("same", pub)


def test_wrong_key_is_refused(keys):
    _, pub = keys
    other, _ = reportcrypto.generate_keypair()
    with pytest.raises(ValueError, match="none of your keys match"):
        reportcrypto.decrypt(reportcrypto.encrypt("x", pub), [other])


def test_tampered_report_is_refused(keys):
    priv, pub = keys
    armored = reportcrypto.encrypt("secret text", pub)
    lines = armored.splitlines()
    raw = bytearray(base64.b64decode("".join(lines[1:-1])))
    raw[-1] ^= 1
    b64 = base64.b64encode(bytes(raw)).decode()
    with pytest.raises(ValueError, match="damaged"):
        reportcrypto.decrypt("\n".join([lines[0], b64, lines[-1]]), [priv])


def test_message_hides_everything_but_name(keys):
    priv, _ = keys
    msg = feedback.build_message("The download froze", name="Clara", log="Saved /x/video.mp4")
    assert msg.startswith("Name: Clara\n-----BEGIN CLIPCLAW REPORT")
    for secret in ("froze", "video.mp4", feedback.username(), "Python"):
        assert secret not in msg
    inner = reportcrypto.decrypt(msg, [priv])
    assert "The download froze" in inner
    assert "video.mp4" in inner
    assert "User: " + feedback.username() in inner


def test_no_name_means_nothing_visible(keys):
    msg = feedback.build_message("hi")
    assert msg.startswith("-----BEGIN CLIPCLAW REPORT")


def test_long_log_is_trimmed_to_fit(keys):
    priv, _ = keys
    import os
    log = "\n".join(f"line {i} {os.urandom(30).hex()}" for i in range(2000))
    msg = feedback.build_message("big", log=log)
    assert len(msg.encode()) <= feedback.MAX_BYTES
    inner = reportcrypto.decrypt(msg, [priv])
    assert "line 1999 " in inner  # newest lines kept
    assert "earlier lines left out" in inner


def test_plain_when_no_key(monkeypatch):
    monkeypatch.setattr(feedback, "REPORT_PUBLIC_KEY", "")
    assert "hello" in feedback.build_message("hello")


def test_keys_cli_and_decrypt_file(tmp_path, capsys, monkeypatch):
    keyfile = tmp_path / "k.key"
    reportkeys.keys_main(["new", "--out", str(keyfile)])
    out = capsys.readouterr().out
    pub = out.split("Public key (put this in ClipClaw):\n")[1].split("\n")[0]
    with pytest.raises(SystemExit):
        reportkeys.keys_main(["new", "--out", str(keyfile)])  # won't overwrite
    monkeypatch.setattr(feedback, "REPORT_PUBLIC_KEY", pub)
    saved = tmp_path / "reports.txt"
    saved.write_text(feedback.build_message("first", name="A") + "\n\n" + feedback.build_message("second"))
    reportkeys.decrypt_main([str(saved), "--key", str(keyfile)])
    out = capsys.readouterr().out
    assert "Report 1" in out and "first" in out and "second" in out


def test_safe_text_strips_terminal_escapes():
    nasty = "hi\x1b]52;c;ZWNobyBwd25lZA==\x07 there\r\nnext\tline ‮evil"
    out = reportkeys.safe_text(nasty)
    assert "\x1b" not in out and "\x07" not in out and "‮" not in out
    assert out == "hi?]52;c;ZWNobyBwd25lZA==? there\nnext\tline ?evil"


def test_decrypted_report_is_printed_safely(tmp_path, capsys, monkeypatch):
    keyfile = tmp_path / "k.key"
    reportkeys.keys_main(["new", "--out", str(keyfile)])
    pub = capsys.readouterr().out.split("Public key (put this in ClipClaw):\n")[1].split("\n")[0]
    monkeypatch.setattr(feedback, "REPORT_PUBLIC_KEY", pub)
    saved = tmp_path / "reports.txt"
    saved.write_text(feedback.build_message("clear screen \x1b[2J here"))
    reportkeys.decrypt_main([str(saved), "--key", str(keyfile)])
    out = capsys.readouterr().out
    assert "\x1b" not in out and "clear screen ?[2J here" in out


def test_key_file_is_private_and_bom_is_ok(tmp_path, capsys):
    import os
    import stat

    keyfile = tmp_path / "k.key"
    reportkeys.keys_main(["new", "--out", str(keyfile)])
    capsys.readouterr()
    if os.name != "nt":
        assert stat.S_IMODE(keyfile.stat().st_mode) == 0o600
    # Saved again by an editor as "UTF-8 with BOM".
    keyfile.write_bytes(b"\xef\xbb\xbf" + keyfile.read_bytes())
    assert len(reportkeys._read_keys([keyfile])) == 1


def test_bad_key_line_gives_a_message_not_a_traceback(tmp_path):
    keyfile = tmp_path / "k.key"
    keyfile.write_text("not a key\n")
    with pytest.raises(SystemExit) as exc:
        reportkeys._read_keys([keyfile])
    assert "Line 1" in str(exc.value)
