"""`board doctor`'s speech lines: what this machine can speak and hear, and
one word spoken and heard back.

    dry      per kind, the chain `agents/speech.chain` would walk with each
             recipe's reason when it is passed over, then the local recipe's
             state: `say` and its voices, espeak-ng, whisper-cli and its
             model
    witness  one word, picked at random, through the TTS chain and back
             through the STT chain; it passes only when the word comes back

Nothing is written outside a scratch directory but the cost lines the state
directory keeps for sessionless speech.
"""

import os
import random
import re
import shutil
import tempfile

from tutorboard import paths, platforms
from tutorboard.agents import speech
from tutorboard.speech import audio

WORDS = ("orange", "window", "garden", "yellow", "river", "music",
         "pencil", "table")
LANG = "en-US"


def _chain_line(kind, lang, cfg):
    said = []
    for name, why in speech.explain(kind, lang, cfg):
        said.append(name if not why else "%s (%s)" % (name, why))
    return "speech %-7s %s: %s" % (kind, lang, ", then ".join(said))


def local_state(cfg=None):
    """`[(ok, line)]`: the local recipe's TTS and STT, as they stand on
    this machine."""
    cfg = speech.load() if cfg is None else cfg
    spec = (cfg.get("recipes") or {}).get(speech.LOCAL) or {}
    out = []
    say = shutil.which(((spec.get("tts") or {}).get("cmd") or ["say"])[0])
    voices = speech.say_voices(say) if say else []
    langs = sorted(set(v for _n, v in voices if v))
    picks = ", ".join("%s %s" % (lang, speech.say_voice(spec, lang))
                      for lang in ("zh-CN", "ja-JP", "fr-FR", "en-US")
                      if speech.say_voice(spec, lang))
    espeak = shutil.which("espeak-ng")
    espeak_hint = "brew install espeak-ng" if platforms.is_mac() else \
        "install espeak-ng with your package manager"
    out.append((bool(say or espeak), "local tts:    %s; %s" % (
        "say, %d voices in %d languages (%s)" % (len(voices), len(langs), picks)
        if say else "no `say`",
        "espeak-ng %s (Irish and any language macOS lacks)" % espeak if espeak
        else "espeak-ng MISSING, so Irish (ga) has no local voice "
             "(%s)" % espeak_hint)))
    whisper = shutil.which(((spec.get("stt") or {}).get("cmd") or ["whisper-cli"])[0])
    model = speech.model_path(spec)
    whisper_hint = "brew install whisper.cpp" if platforms.is_mac() else \
        "install whisper.cpp with your package manager"
    model_hint = ("bash scripts/speech-model.sh" if platforms.is_mac()
                  else "place a ggml model in %s" % paths.MODELS)
    out.append((bool(whisper and model), "local stt:    %s" % (
        "whisper-cli %s with %s" % (whisper, model) if whisper and model
        else "whisper-cli MISSING (%s)" % whisper_hint if not whisper
        else "whisper-cli %s, but no model in %s (%s)"
        % (whisper, paths.MODELS, model_hint))))
    conv = [t for t in ("afconvert", "ffmpeg") if shutil.which(t)]
    out.append((bool(conv), "audio:        %s" % (
        " and ".join(conv) + ("" if "ffmpeg" in conv else
                              "; ffmpeg MISSING, so a WebM take cannot be read")
        if conv else "neither afconvert nor ffmpeg: no take can be read")))
    return out


def witness(cfg=None):
    """`(ok, line)`: one word spoken by the TTS chain and heard by the STT
    chain."""
    cfg = speech.load() if cfg is None else cfg
    word = random.choice(WORDS)
    box = tempfile.mkdtemp(prefix="speech-witness-")
    try:
        m4a = os.path.join(box, "said.m4a")
        try:
            _got, spoke = speech.run("tts", LANG, {"text": word, "dest": m4a}, cfg=cfg)
            wav = audio.to_wav16k(m4a, os.path.join(box, "said.wav"))
            heard, heard_by = speech.run("stt", LANG, {"wav": wav}, cfg=cfg)
        except (speech.Refused, audio.Unconvertible) as exc:
            return False, "FAIL speech    %s" % " ".join(str(exc).split())[:400]
        said = heard.get("text") or ""
        if word not in re.findall(r"[a-z]+", said.lower()):
            return False, ("FAIL speech    %s spoke '%s' and %s heard '%s'"
                           % (spoke, word, heard_by, said[:80]))
        return True, ("ok   speech    %s spoke '%s' and %s heard it back"
                      % (spoke, word, heard_by))
    finally:
        shutil.rmtree(box, ignore_errors=True)


def report(dry=False, cfg=None, out=print):
    """Print the speech lines; True when nothing failed. Dry, the state alone
    never fails: a Mac without whisper still teaches. On Windows and Linux
    Azure and local speech are optional, so the check is skipped and never
    fails."""
    if not platforms.is_mac():
        out("speech   optional (Azure and local speech are not required "
            "on %s)" % platforms.platform_name())
        return True
    cfg = speech.load() if cfg is None else cfg
    for kind in speech.KINDS:
        out(_chain_line(kind, LANG, cfg))
    for _ok, line in local_state(cfg):
        out(line)
    if dry:
        return True
    ok, line = witness(cfg)
    out(line)
    return ok
