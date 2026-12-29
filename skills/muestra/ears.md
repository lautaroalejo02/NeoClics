# Leer ears

`render` corre ears y devuelve `data.metrics_summary` (el `metrics.summary` de esa versión): es lo
que leés primero. El detalle completo queda en `renders/vNNN/metrics.json` (`versions.get` → `metrics`):

```
v004: -13.1 LUFS (target -12), pico -1.0 dBTP, PLR 12.2 | 0 problema(s), 2 aviso(s)
- aviso sample_detuned: ... -> poné `chops.c1.warp.pitch_semitones: -0.45` ...
```

Cada alarma (`metrics.alarms[]`) trae `severity` (`error` = problema, `warn` = aviso,
`info`), `code`, dónde (`bar`/`beat` del proyecto, `at_s`, `track`, `lane`, `chop`,
`where[]`), `value` vs `threshold` con `unit`, `message` en castellano y `fix` (un cambio
concreto en `song.yaml`). `metrics.skipped` dice qué no se pudo medir y por qué: si algo
está ahí, **no** está verificado.

El resumen incluye los checks omitidos y sus motivos. En instrumentos el chequeo de
sidechain necesita una referencia seca del instrumento, no un stem de chop inexistente.
`sample_detuned` con señal débil/solo predicción es `info`, expone `confidence`, no ofrece
un arreglo automático: confirmalo de oído. `tonal.detune[].confidence` expone la fuerza
de la medición (heurística). Una cuarta/quinta posiblemente intencional tampoco ofrece
una transposición destructiva como fix.

Comparar dos versiones: `ears.compare(version_a, version_b)` → `lufs_delta`, `brightness`
(brighter/darker), `low_end` (heavier/lighter), `track_level_delta_db`, `balance_delta_db`,
`alarms_fixed`, `alarms_introduced`, `alarms_kept`, `notes` (incluye notas de balance:
"el sample bajó X dB respecto de la batería"). Usalo después de cada iteración: un cambio
puede arreglar una cosa y romper otra (pasó en la receta: bajar el bombo hizo que el bajo
lo tapara).

## Regla de uso

1. `error` y los avisos técnicos claros: corregí antes de mostrar.
2. Avisos de gusto o con medición débil: mostrá y preguntá.
3. Ninguna alarma ≠ suena bien. Ver [Lo que ears no puede decirte](#lo-que-ears-no-puede-decirte).

## Volumen y dinámica

| code | qué significa | qué cambiar |
|---|---|---|
| `clipping` (error) | picos planos a 0 dBFS en el mix | bajá el track que más pega (`technical.tracks` peak), menos `drive_db`; nunca subas el master para compensar |
| `true_peak_hot` | true peak > -0.5 dBTP | `ceiling_db: -1` en el limitador del master |
| `loudness_off_target` | LUFS lejos de `target_lufs` | ver abajo |
| `over_compressed` | PLR < 6 dB (warn) / < 4 (error): aplastado, el bombo pierde golpe | menos `ratio`/threshold más alto en el master, `target_lufs` más bajo |
| `mix_silent`, `no_loudness_target` | nada suena / no hay target | revisá `mute` y ventanas; agregá `target_lufs: -12` |

### loudness_off_target

El master aplica la ganancia hacia `target_lufs` **después** de sus efectos y después un
limitador de seguridad. Si el mix tiene mucho pico relativo (PLR > ~10 dB, casi siempre el
bombo), ese limitador se come 1-3 LU y no llega. Medido en Tiger Rag: target -10 → -12.0,
-11 → -12.5, -12 → -13.0. **Subir `master.gain_db` no cambia nada** (la normalización lo
anula: verificado; desde WP11 el `fix` de ears ya no lo sugiere y nombra el track de batería).
Qué sí sirve (medido en el demo de WP11, -12.96 con target -10: batería -6 dB → -11.34,
sample +6 / bajo +3 → -12.05, target -13 → -14.39):

- aceptar un target realista (-12 para loops con sample viejo y bombo punchy);
- bajar el pico: bombo -2 dB, compresor en el master (`threshold_db: -18, ratio: 3`);
- subir el cuerpo: sample y bajo (`gain_db`) para que el bombo pese menos en los picos.

Lo segundo y lo tercero cambian el sonido: hacelo de a uno y contalo.

## Balance de mezcla (WP18)

Cada resumen trae una línea `balance:` aunque no haya alarmas — los roles medidos mientras
suenan, en dB contra el más fuerte:

```
balance: sample 0, bombo -17.7, resto de batería -20.8, bajo -31.9 dB   ← solo se oye el disco
balance: bombo 0, bajo -2, sample -5, resto de batería -8 dB            ← sano
```

Leéla siempre: si el sample manda por ≥ 15 dB, la batería y el bajo no existen aunque los
otros checks estén verdes. Ojo: es medición de stems, no percepción — un balance parejo no
garantiza que suene parejo (masking, pan, arreglo).

| code | qué significa | qué cambiar |
|---|---|---|
| `balance_buried` (error) | bombo / batería / bajo / sample ≥ 16 dB por debajo del más fuerte: no se escucha | **nunca** subas todo: el master nivela. Bajá `tracks.<dominante>.gain_db` o subí el del rol enterrado (el `fix` da números) |
| `balance_kick_back` / `balance_drums_back` / `balance_bass_back` | ese rol ≥ 10 dB abajo del sample (o de los otros instrumentos): el groove pierde peso | subí el rol ~la mitad del hueco o bajá el sample |
| `balance_sample_back` | el sample ≥ 12 dB abajo del bombo: se pierde el tema | subí `tracks.sample.gain_db` o bajá el bombo |
| `balance_bass_front` | el bajo ≥ 10 dB por encima del bombo | bajá el bajo o subí el bombo |
| `balance_drums_front` | la batería ≥ 14 dB por encima del sample: tapa el tema | bajá `tracks.<drums>.gain_db` o los `gain_db` de los lanes |
| `balance_dominant` | un rol manda ≥ 14 dB sobre el segundo | subirle `gain_db` ya no lo hace sonar más (el limitador trabaja por él): bajalo o subí el resto |

Umbrales en `ears.toml` (`balance_back_db` 10, `balance_sample_back_db` 12,
`balance_buried_db` 16, `balance_dominant_db` 14, `balance_front_db` 10,
`balance_drums_front_db` 14, `balance_active_gate_db` 20): puntos de partida medidos en
proyectos reales, nadie los validó de oído.

## Balance espectral (`spectral_<banda>_excess|deficit`)

Bandas: `sub` 20-60, `bass` 60-250, `low_mid` 250-500, `mid` 500-2k, `high_mid` 2-4k,
`presence` 4-8k, `air` 8-20k Hz, comparadas con una referencia "dance" que es un **modelo,
no medida en discos de future funk**. Son las alarmas menos confiables.

- `sub_deficit`: falta peso abajo. Opciones: `synth-bass` en vez de `finger-bass`, bajo +3
  dB, bombo más largo (`library.search query="kick long boomy"`). Preguntá antes: con un
  finger-bass siempre aparece (medido -8/-9 dB).
- `low_mid_excess` ("barro"): menos `saturation` en el bajo, high-pass del sample más alto
  (+30-50 Hz), bajo -2 dB.
- `presence_deficit`/`air_deficit` ("apagado"): si hay un low-pass automatizado es a
  propósito (ears lo baja a `info`). En un disco viejo es el color del disco: decilo. Si no,
  hats +2 dB o abrir el low-pass.
- Excesos en una banda nombran el track culpable: tocá ese.

Es un promedio del loop: 4 compases oscuros y 12 brillantes se compensan.

## Graves: bombo, bajo, sample, sidechain

| code | qué significa | qué cambiar |
|---|---|---|
| `low_end_collision` | en ≥ 25 % de los bombos otro track suena a < 6 dB del bombo en 40-150 Hz | sample: `highpass` 150-200 Hz o sidechain; bajo: sidechain (`depth` 0.5-0.6, `release_ms` 80-100) o notas a contratiempo |
| `sidechain_missing` (error) | el sample no se agacha (< 1.5 dB) | `key_track`/`key_lane` correctos, `depth` ≥ 0.4, el key track no muteado |
| `sidechain_weak` | se agacha < 40 % de lo nominal | `depth` +0.15 |
| `sidechain_no_recovery` | no se recupera antes del próximo golpe ("siempre agachado") | `release_ms` más corto (100-140 a 120-130 BPM) |
| `no_sidechain` (info) | hay sample y bombo pero no hay sidechain | agregalo (es la firma del género) |

Medido (corpus de ears): `depth` 0.6 → ~6 dB de dip; 0.45 → 4.1; 0.3 → 2.4 (débil). En
Tiger Rag: 0.5 → 5.6 dB, recupera en 178 ms. `low_end_masking.sidechain[]` trae
`measured_dip_db` y `recovery_ms` para comparar versiones. Sin stems de la fuente en caché
(samples de librería) el sidechain no se verifica: mirá `skipped`.

## Grilla

| code | qué significa | qué cambiar |
|---|---|---|
| `grid_offset` | todo el sample llega tarde/temprano (> 15 ms, mediana) | `chops.<id>.start_offset_beats` con el valor del `fix` (N ms = N·bpm/60000 beats) |
| `grid_drift` | el loop se va corriendo dentro del chop (el disco acelera/frena) | `warp.mode: stretch` en ese chop (+ `pitch_semitones` para mantener el tono que daba el resample) o un chop más corto |
| `clip_offset` | una repetición sola está corrida | revisá ese clip (`offset_beats`) |
| `grid_unverified` (info) | ears **no pudo medir** si el sample cae en la grilla: material denso (un ataque en casi cada semicorchea, swing, adornos) donde su propia prueba falla (corre los ataques ±20 ms y no lo mide bien) | nada automático: pedile al humano que escuche el loop contra el bombo; si se siente corrido, `source.regrid` o `start_offset_beats`. `alignment.tracks.<t>.verified/confidence` dicen cuánto confiar |
| `lane_offset` | un lane de batería llega tarde (one-shot con silencio al principio) | cambiá el `sample` de ese lane |
| `notes_offset` | notas de un instrumento fuera de tiempo (presets de ataque lento) | info; cambiá preset si molesta |
| `swing_mismatch` (info) | las semicorcheas del sample swinguean más que la batería | `pattern.swing` al valor del `fix` |

Corrimientos > 1/8 de beat se leen con signo cambiado. Material sin ataques (pads) no se
mide.

## Tonalidad y afinación

| code | qué significa | qué cambiar |
|---|---|---|
| `bass_sample_clash` | el bajo encajaría mejor transpuesto (`best_shift_semitones`) | transponé el bajo esa cantidad (todas las notas) |
| `bass_chord_clash` | en algunos compases el bajo toca una nota que choca con el acorde del sample (`tonal.bass_vs_chords`: compases y ejemplos "F over E (bar 3)") | mové esas notas a la fundamental, tercera o quinta del acorde de ese compás (`tonal.chords`) |
| `bass_pitch_off` / `bass_detuned` | el instrumento del bajo suena a otra altura que sus notas escritas (medido con seguidor de tono) | transponé las notas o corregí el preset; no toques el sample |
| `track_transposed` | un track encaja con `meta.key` corrido k semitonos | aviso solo si k no es ±5/±7 y el bajo y el sample no encajan entre sí; si no, ears lo baja a `info` ("probablemente a propósito": pedal de dominante) |
| `key_mismatch` | el mix suena en otra tonalidad que `meta.key` | con confianza < 0.4, no persigas el número; confiá en `bass_vs_sample` |
| `sample_detuned` | el sample cae entre dos notas | ver abajo |

### sample_detuned

Dos variantes, decí cuál es:

- **medido** (`tonal.detune[].measured_cents` con valor): la afinación del stem se midió con
  fuerza suficiente. Corregí: el `fix` da `pitch_semitones` o un `meta.bpm` que cae en
  semitono entero.
- **medido, señal débil**: la medición del render no llega a `tuning_min_strength` pero
  existe; desde WP11 le gana a la predicción (que asume un disco en La 440): si ya
  compensaste un disco corrido (Tiger Rag: -45 cents) y el render mide cerca de 0, no hay
  alarma; si mide desafinado, el `fix` sale de la medición. Una medición débil nunca crea
  una alarma que la predicción no tenga.
- **previsto por el resample (sin medir)**: no hubo ninguna medición; ears calculó
  `12·log2(bpm/local_bpm)` y asume La 440. Contáselo al humano y pedile que confirme de oído
  ("¿el bajo y el sample suenan afinados juntos o baten?").

Las estimaciones de tonalidad en discos viejos saltan entre versiones (Tiger Rag: C#, F,
F#, B con confianzas 0.07-0.54). Usá `bass_vs_sample.fit` (0..1, ≥ 0.45 = encaja) como guía
principal.

## Clicks

| code | qué significa | qué cambiar |
|---|---|---|
| `click` | salto en el borde de un clip o nota | chop: `fade_ms` 10-15; nota: otro preset o notas que no se cortan en seco (el ataque propio del preset, como el "slap" de `slap-bass`, ya no cuenta como click) |
| `loop_seam_click` | salto en la vuelta del loop | `fade_ms` del chop, o un chop que cierre mejor (otro candidato) |

No busca clicks fuera de bordes conocidos (automatización, ataque de sidechain).

## Técnicos

| code | qué cambiar |
|---|---|
| `dc_offset` | `highpass` 20 Hz en el track del `fix` o en el master |
| `low_end_phase` | bajo y bombo centrados (`pan: 0`), sin chorus/reverb en ellos |
| `track_silent` | track que no suena: `mute`, ventana `at_bar`/`until_bar`, notas fuera de la ventana, gain |
| `track_inaudible` | suena ≥ 20 dB debajo del resto: subí `gain_db` o sacalo |

## Lo que ears no puede decirte

- Si el loop es lindo, aburrido, si el chop corta una palabra o una frase a la mitad, si el
  groove "camina", si es el sample correcto para el estilo.
- Artefactos de stretch/pitch (warble), de separación (stems "con agua"), aliasing,
  distorsión fea, reverb que embarra.
- Problemas de un beat: tonalidad y espectro son promedios del loop.
- Enmascaramiento fuera de 40-150 Hz (un clap que tapa la voz en 1-4 kHz).
- Si el bombeo del sidechain tiene la velocidad musical correcta.
- Micro-timing < 15 ms (el "atrás" del groove).
- El estilo: `style_similarity` no está implementado (siempre `null`).

Por eso el humano escucha. Vos decís qué mediste y qué tiene que juzgar él.
