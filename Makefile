# APGI UNO Q hardware apps

PYTHON ?= python3
PORT ?= /dev/ttyHS1

.PHONY: help setup setup-board link-take link-give link-status check test compile selftest bench-sim clean
.PHONY: golden fetch-golden stub-compile runnability run-record
.PHONY: sim sim-hub sim-viz sim-response sim-onef sim-homeostat
.PHONY: run-a1 run-a5 run-b2-loopback run-b2-bounce run-b2-rt run-c5-step
.PHONY: run-c5-reactive run-c5-allostatic run-c5-apgi run-c3-analyze clean clean-preview

.DEFAULT_GOAL := help

help:
	@echo "APGI UNO Q hardware app targets"
	@echo "  setup                 install board-side Python packages"
	@echo "  link-take             stop arduino-router and free $(PORT)"
	@echo "  link-give             return $(PORT) to arduino-router"
	@echo "  link-status           show who owns $(PORT) and the start-gate line"
	@echo "  check / test          board-free checks: package consistency, A0, A1 and D1 tests, C3 self-test"
	@echo "  compile               compile Python sources without executing them"
	@echo "  selftest              run the C3 DFA/PSD offline self-test"
	@echo "  bench-sim             run the A0 verification bench against its simulated MCU"
	@echo "  fetch-golden          download the pinned SSOT golden vectors (apgi-lean)"
	@echo "  golden                run the golden vectors on apgi_ref and A0's implementation"
	@echo "  stub-compile          g++ syntax check of every sketch (not the real core; CI builds that)"
	@echo "  runnability           regenerate the runnable/pending/blocked table in RUNNABILITY.md"
	@echo "  run-record            archive a board run (APP=A0|A1|B2 LOGS=dir) under runs/"
	@echo "  sim-hub               run the simulated sensor hub MCU"
	@echo "  sim-viz               run the simulated ignition visualizer MCU"
	@echo "  sim-response          run the simulated response-box MCU"
	@echo "  sim-onef              run the simulated 1/f MCU"
	@echo "  sim-homeostat         run the simulated thermal-homeostat MCU"
	@echo "  run-a1                run Split-brain HIL host"
	@echo "  run-a5                run Precision-array host"
	@echo "  run-b2-loopback       run Response-box loopback test"
	@echo "  run-b2-bounce         run Response-box button-bounce test"
	@echo "  run-b2-rt             run Response-box reaction-time test (needs ethics approval first)"
	@echo "  run-c5-step           run Thermal-homeostat step test"
	@echo "  run-c5-reactive       run Thermal-homeostat reactive control"
	@echo "  run-c5-allostatic     run Thermal-homeostat allostatic control"
	@echo "  run-c5-apgi           run Thermal-homeostat APGI control"
	@echo "  run-c3-analyze        analyze C3 CSV (use CSV=path [PNG=path])"
	@echo "  clean                 remove disposable caches/temp files (prompts first)"
	@echo "  clean-preview         preview cleanup without deleting anything"
	@echo "  clean ARGS='--delete-logs --generated --yes' for optional outputs"

setup:
	sh tools/setup_board.sh

setup-board: setup

link-take:
	sh tools/link.sh take

link-give:
	sh tools/link.sh give

link-status:
	sh tools/link.sh status

compile:
	$(PYTHON) -m compileall -q -x '(^|/)(\.venv|venv|env)/' .

check test: compile
	$(PYTHON) tests/test_common.py
	$(PYTHON) tests/test_tolerance_rule.py
	$(PYTHON) tests/test_sensor_states.py
	$(PYTHON) tests/test_link_sh.py
	$(PYTHON) tests/test_b2_la_compare.py
	$(PYTHON) tests/test_run_record.py
	$(PYTHON) tests/test_clean_project.py
	cd A0_verification_bench && $(PYTHON) tests/test_gen.py && $(PYTHON) tests/test_impl_vs_ref.py && $(PYTHON) tests/test_mutations.py
	$(PYTHON) A1_split_brain_hil/a1_tests.py --mutations
	@if [ -f golden/golden_vectors.json ]; then $(PYTHON) common/golden.py --impl; \
	  else echo "golden vectors not fetched (make fetch-golden): skipped"; fi
	$(PYTHON) tools/runnability.py --check
	$(PYTHON) D1_gated_agent/d1_tests.py --mutations
	$(PYTHON) D1_gated_agent/d1_agent_tests.py
	$(PYTHON) C3_one_over_f/c3_selftest.py

selftest:
	$(PYTHON) C3_one_over_f/c3_selftest.py

fetch-golden:
	sh tools/fetch_golden.sh

golden:
	$(PYTHON) common/golden.py --impl

stub-compile:
	sh tools/stub_compile.sh

runnability:
	$(PYTHON) tools/runnability.py --write

run-record:
	$(PYTHON) tools/run_record.py $(APP) $(LOGS) $(ARGS)

bench-sim:
	cd A0_verification_bench && $(PYTHON) a0_bench.py --sim $(ARGS)

sim:
	@test -n "$(MODE)" || (echo "Usage: make sim MODE=hub|viz|response|onef|homeostat" >&2; exit 2)
	$(PYTHON) tools/sim_mcu.py $(MODE)

sim-hub:
	$(PYTHON) tools/sim_mcu.py hub

sim-viz:
	$(PYTHON) tools/sim_mcu.py viz

sim-response:
	$(PYTHON) tools/sim_mcu.py response

sim-onef:
	$(PYTHON) tools/sim_mcu.py onef

sim-homeostat:
	$(PYTHON) tools/sim_mcu.py homeostat

run-a1:
	cd A1_split_brain_hil && $(PYTHON) a1_host.py live --port $(PORT) $(ARGS)

run-a5:
	cd A5_precision_array && $(PYTHON) a5_host.py run --port $(PORT) $(ARGS)

run-b2-loopback:
	cd B2_response_box && $(PYTHON) b2_host.py loopback --port $(PORT) $(ARGS)

run-b2-bounce:
	cd B2_response_box && $(PYTHON) b2_host.py bounce --port $(PORT) $(ARGS)

run-b2-rt:
	cd B2_response_box && $(PYTHON) b2_host.py rt --port $(PORT) $(ARGS)

run-c5-step:
	cd C5_thermal_homeostat && $(PYTHON) c5_host.py step --port $(PORT) $(ARGS)

run-c5-reactive:
	cd C5_thermal_homeostat && $(PYTHON) c5_host.py reactive --port $(PORT) $(ARGS)

run-c5-allostatic:
	cd C5_thermal_homeostat && $(PYTHON) c5_host.py allostatic --port $(PORT) $(ARGS)

run-c5-apgi:
	cd C5_thermal_homeostat && $(PYTHON) c5_host.py apgi --port $(PORT) $(ARGS)

run-c3-analyze:
	@test -n "$(CSV)" || (echo "Usage: make run-c3-analyze CSV=path/to/c3.csv [PNG=path]" >&2; exit 2)
	cd C3_one_over_f && $(PYTHON) c3_analyze.py $(abspath $(CSV)) --png "$(if $(PNG),$(abspath $(PNG)),c3_result.png)"

clean:
	$(PYTHON) tools/clean_project.py $(ARGS)

clean-preview:
	$(PYTHON) tools/clean_project.py --dry-run $(ARGS)
