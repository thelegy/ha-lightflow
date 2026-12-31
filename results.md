# Effect controls in Home Assistant

[The same three tests](test_effects.py) ran on each version with Home Assistant Core 2026.12.2 and a simulated bulb. Each test starts with warm white at 80% brightness.

## Before this PR · main · [4639b18](https://github.com/thelegy/ha-lightflow/commit/4639b18004c444adc5b297fd75bf38a48a76e7b9)

```text
============================= test session starts ==============================
collecting ... collected 3 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum PASSED [ 33%]
tests/test_effects.py::test_stopping_the_dimmed_effect_restores_80_percent FAILED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off FAILED [100%]

=================================== FAILURES ===================================
_____________ test_stopping_the_dimmed_effect_restores_80_percent ______________
tests/test_effects.py:43: in test_stopping_the_dimmed_effect_restores_80_percent
    assert round(bulb["brightness"] * 100 / 255) == 80
E   assert 20 == 80
E    +  where 20 = round(((51 * 100) / 255))
_____________ test_powering_the_lamp_back_on_keeps_the_effect_off ______________
tests/test_effects.py:52: in test_powering_the_lamp_back_on_keeps_the_effect_off
    assert virtual["effect"] == "off"
E   AssertionError: assert 'breathe' == 'off'
E     
E     - off
E     + breathe
=========================== short test summary info ============================
FAILED tests/test_effects.py::test_stopping_the_dimmed_effect_restores_80_percent - assert 20 == 80
 +  where 20 = round(((51 * 100) / 255))
FAILED tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off - AssertionError: assert 'breathe' == 'off'
  
  - off
  + breathe
========================= 2 failed, 1 passed in 3.87s ==========================
```

## After · PR #33 · [4fdcda8](https://github.com/thelegy/ha-lightflow/commit/4fdcda84ffaed96af562d3897831f40d49f434b7)

```text
============================= test session starts ==============================
collecting ... collected 3 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum PASSED [ 33%]
tests/test_effects.py::test_stopping_the_dimmed_effect_restores_80_percent PASSED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off PASSED [100%]

============================== 3 passed in 3.78s ===============================
```

## Original report · before the virtual lamp refactor · [e72039c](https://github.com/thelegy/ha-lightflow/commit/e72039cbcc56a5098fc4dd85e15681a487469fa3)

```text
============================= test session starts ==============================
collecting ... collected 3 items

tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum FAILED [ 33%]
tests/test_effects.py::test_stopping_the_dimmed_effect_restores_80_percent FAILED [ 66%]
tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off FAILED [100%]

=================================== FAILURES ===================================
_______________ test_only_the_bulb_changes_color_during_spectrum _______________
tests/test_effects.py:34: in test_only_the_bulb_changes_color_during_spectrum
    assert virtual["color_temp_kelvin"] == 3200
E   assert None == 3200
_____________ test_stopping_the_dimmed_effect_restores_80_percent ______________
tests/test_effects.py:43: in test_stopping_the_dimmed_effect_restores_80_percent
    assert round(bulb["brightness"] * 100 / 255) == 80
E   assert 20 == 80
E    +  where 20 = round(((51 * 100) / 255))
_____________ test_powering_the_lamp_back_on_keeps_the_effect_off ______________
tests/test_effects.py:52: in test_powering_the_lamp_back_on_keeps_the_effect_off
    assert virtual["effect"] == "off"
E   AssertionError: assert 'breathe' == 'off'
E     
E     - off
E     + breathe
=========================== short test summary info ============================
FAILED tests/test_effects.py::test_only_the_bulb_changes_color_during_spectrum - assert None == 3200
FAILED tests/test_effects.py::test_stopping_the_dimmed_effect_restores_80_percent - assert 20 == 80
 +  where 20 = round(((51 * 100) / 255))
FAILED tests/test_effects.py::test_powering_the_lamp_back_on_keeps_the_effect_off - AssertionError: assert 'breathe' == 'off'
  
  - off
  + breathe
============================== 3 failed in 3.95s ===============================
```

