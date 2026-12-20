# 🛡️ CCFI — Code and Control Flow Integrity for Embedded Systems

**CCFI** is a B.Sc. final project implementing a **Code and Control Flow Integrity** mechanism for embedded systems. The solution is designed as a lightweight, architecture-agnostic add-on module, making it easy to adapt to different embedded targets beyond the one it was originally designed for.

> Developed by **Avihay Grigiac** and **Itai Riven** at the Faculty of Engineering, Bar-Ilan University.

---

## 🔍 What is CFI?

**Control Flow Integrity (CFI)** is a security technique that prevents attackers from redirecting program execution (e.g. via buffer overflows or return-oriented programming). This project extends the concept to **Code integrity** as well — ensuring that the code itself hasn't been tampered with at runtime — making it **CCFI** (Code + Control Flow Integrity).

---

## ✨ Features

- Add-on implementation — does not require modifying the target application's source code
- Architecture-agnostic design for easy porting
- Implemented in Python and MATLAB for analysis and simulation
- Validated in simulation (ARMv7 on QEMU)
- Based on published academic research (see project book)

---

## 🏗️ Tech Stack

| Component | Technology |
|-----------|-----------|
| Core implementation | Python 3 |
| Signal analysis & simulation | MATLAB |
| Embedded target code | Assembly |

---

## 📂 Project Structure

```
Final-project--CFI/
├── Python_code/                          # Main CCFI implementation in Python
├── matlab/                               # MATLAB simulation and analysis scripts
├── tools/                                # Python port of the MATLAB model, builds dashboard data
├── docs/                                 # Interactive dashboard (static page + data.json)
├── MATLAB.zip                            # Compressed MATLAB workspace
├── README.md                             # This file
├── Midterm Presentation - Code and       # Mid-project academic presentation
│   Control Flow Integrity.pptx
└── Project Book_Avihay Grigiac          # Full project book (background,
    and Itai Riven.pdf                    # design, results)
```

---

## 📊 Interactive Dashboard ||  https://agrrr.github.io/Final-project--CFI/

The `docs/` folder holds a static dashboard for the SHA benchmark:

- **Control-flow graph explorer:** all 48 basic blocks, with each block's instructions, entry signature, stored signature and update value.
- **Play mode:** watch each instruction word reach the CPU and the checker in parallel. In "all flows" mode the run forks at every conditional branch and checks every legal path: 48 blocks and all 55 block entrances, with no false alarms. A fault can be injected into any block to see the flag raised.
- **Attack lab:** inject a fault (bit flips, burst, substituted or skipped instruction, illegal jump, or a crafted multiple of g(x)) and watch the CRC checker recompute the signature word by word in the browser.
- **Detection rates:** 20,000 simulated runs per fault type, plus every illegal jump between blocks.
- **15 MiBench programs:** the benchmarks from the project book, recompiled from source with the ARM GCC toolchain (4,076 blocks in total). Pick a program and function at the top of the page; every view follows the choice.
- **Design choices:** block sizes before and after splitting, the generator polynomial, and protected-memory cost.

The data is rebuilt by `tools/`, a Python port of the MATLAB signature, simulator and attacker code. It checks every signature and update value against `matlab/part1_compile/sha_flow_compiled.csv` before writing anything.

```bash
python3 tools/build_data.py . docs/data.json   # rebuild the data
python3 -m http.server -d docs 8000            # open http://localhost:8000
```

To recompile the MiBench programs (needs `arm-linux-gnueabihf-gcc` and a checkout of [MiBench](https://github.com/embecosm/mibench)):

```bash
tools/compile_mibench.sh <path-to-mibench> build/   # writes docs/bench/*.json
```

---

## 🚀 Getting Started

### Prerequisites
- Python 3.7+
- MATLAB (R2019b or later recommended)
- ARM GCC cross-toolchain (arm-linux-gnueabihf) with objdump, targeting ARMv7 (simulated in QEMU)

### Running the Python Component

```bash
cd Python_code
python3 main.py
```

### Running the MATLAB Component

1. Open MATLAB.
2. Navigate to the `matlab/` folder.
3. Run the main script:
   ```matlab
   run main.m
   ```

---

## 📄 Documentation

- **Project Book:** [`Project Book_Avihay Grigiac and Itai Riven.pdf`](./Project%20Book_Avihay%20Grigiac%20and%20Itai%20Riven.pdf)
  Full academic documentation including background research, system architecture, implementation details, and results.

- **Midterm Presentation:** [`Midterm Presentation - Code and Control Flow Integrity.pptx`](./Midterm%20Presentation%20-%20Code%20and%20Control%20Flow%20Integrity.pptx)
  Overview of the project's goals and progress at the midterm stage.

---

## 🎓 Academic Context

Final project for the **B.Sc. in Computer Engineering** at the **Faculty of Engineering, Bar-Ilan University**.

---

## 👥 Authors

- **Avihay Grigiac** — [github.com/agrrr](https://github.com/agrrr)
- **Itai Riven**
