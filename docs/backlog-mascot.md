# Backlog: mascot (parked 2026-11-21)

Current state: `android/.../ui/Mascot.kt` — code-drawn blob, moods (idle, listening, thinking, speaking, needs-you,
happy, sad), lip movement driven by the reply WAV's 40 ms loudness envelope (`voice/Speaker.kt`). On Home, tap = mic.

Research findings (Meta Muse and others):
- Muse's mascot "Jolly" is a cream, round, plush character (not an orb). It shows background work as small loop
  animations at the top of the app (e.g. typing). Muse Voice uses a neural real-time avatar driven by the same
  speech stream (~0.9 s response). It can be renamed/re-skinned. Criticised as infantilising, so keep ours minimal.
- Copilot "Mico": floating face that nods while listening and changes colour with mood; can be switched off.
- Duolingo: phoneme timings -> visemes in a Rive state machine; mouth layer runs in parallel with body/idle layers.

Spec to apply when we resume:
- Quantise mouth to 3-4 levels; attack ~40 ms / release ~90 ms smoothing; audio-lead 40-80 ms.
- Idle motion under 2% amplitude; blink every 3-6 s (120 ms close / 140 ms open), random, occasional double.
- Working-in-background: shrink to a chip at the top with a small loop animation.
- Needs approval: one attention hop then stillness + steady glow.
- Respect reduce-motion (ANIMATOR_DURATION_SCALE == 0); offer a toggle to hide the mascot.
- Name ideas: Diya, Bindu, Chiku. Palette option: cream/saffron body, indigo features, marigold/teal glows.

Sources: axios.com/2026/09/25/ai-doom-meta-muse-mascot · creativebloq.com (Meta avatar critique) ·
storyboard18.com (Muse Voice avatars) · aiformortals.co/blog/muse-voice-avatars · engadget.com (Mico) ·
blog.duolingo.com/world-character-visemes
