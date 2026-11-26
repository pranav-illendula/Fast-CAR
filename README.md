# Fast-CAR: Adaptive Multi-Queue Cache Replacement & OS Buffer Pool Engine

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![IEEE Paper](https://img.shields.io/badge/IEEE-Research%20Paper-green.svg)](Fast_CAR_IEEE_Conference_Paper.pdf)
[![Whitepaper](https://img.shields.io/badge/Whitepaper-5--Page%20Report-blueviolet.svg)](Fast_CAR_Technical_Whitepaper.pdf)

**Fast-CAR** is an extensible research testbed and physical operating system page buffer pool engine. It reproduces and extends the landmark FAST '04 **CAR (Clock with Adaptive Replacement)** and **CART (Temporal Filtering)** algorithms, and integrates modern advanced eviction algorithms including **Clock2Q+** (PVLDB 2026), **S3-FIFO** (SOSP 2023), and **SIEVE** (NSDI 2024), alongside classical **ARC**, **Second-Chance CLOCK**, and **LRU** baselines.

In addition to trace-driven algorithmic simulation, Fast-CAR provides a **real 4KB physical OS page buffer cache (`OSBlockCache`)** backed by disk images with dirty-page writebacks and `os.fsync()` persistence, an automated **host OS memory pressure governance engine** (`psutil`), and streaming industrial storage trace parsers (SNIA IOTTA MSR Cambridge & LibCacheSim).

---

## Academic Publications & Project Reports

The repository includes publication-grade documentation:

* **IEEE Conference Research Paper:** [Fast_CAR_IEEE_Conference_Paper.pdf](Fast_CAR_IEEE_Conference_Paper.pdf) (Two-column, 4-page academic paper) | [Markdown Source](IEEE_RESEARCH_PAPER_FAST_CAR.md)
* **Technical Whitepaper & Architecture Report:** [Fast_CAR_Technical_Whitepaper.pdf](Fast_CAR_Technical_Whitepaper.pdf) (5-page systems architecture whitepaper) | [Markdown Source](FAST_CAR_TECHNICAL_WHITEPAPER.md)
* **Technical Background Report:** [PROJECT_TECHNICAL_REPORT.md](PROJECT_TECHNICAL_REPORT.md)

### Research Paper Foundations:
1. **CAR & CART (FAST '04):** Sorav Bansal and Dharmendra S. Modha, *"CAR: Clock with Adaptive Replacement,"* in *Proc. 3rd USENIX Conference on File and Storage Technologies (FAST '04)*, 2004. [Paper Link](https://dl.acm.org/doi/10.5555/1973374)
2. **Clock2Q+ (PVLDB '26):** Yiyan Zhai et al., *"Clock2Q+: A Simple and Efficient Replacement Algorithm for Metadata Cache in VMware vSAN,"* *PVLDB 19(12)*, 2026. [Paper DOI](https://doi.org/10.14778/3827998.3828002) | [arXiv](https://arxiv.org/abs/2511.21958)
3. **S3-FIFO (SOSP '23):** J. Yang, Z. Yue, and K. Rashmi, *"FIFO queues are all you need for cache eviction,"* in *Proc. 29th ACM SOSP*, 2023.
4. **SIEVE (NSDI '24):** Y. Zhang, H. Zhu, B. Berger, and K. Li, *"SIEVE is simpler than LRU: an efficient turn-key eviction algorithm for web caches,"* in *Proc. 21st USENIX NSDI*, 2024.
5. **ARC (FAST '03):** N. Megiddo and D. S. Modha, *"ARC: A Self-Tuning, Low Overhead Replacement Cache,"* in *Proc. 2nd USENIX FAST*, 2003.

---

## 1. Key Features

* **Zero-Movement $O(1)$ Lock-Free Hit Path:** Replaces linked-list pointer updates with in-place atomic reference bit toggles in circular clocks, delivering **$1.92\times$ to $2.22\times$ higher multi-threaded throughput** over locked LRU.
* **Scan Resistance:** Matches ARC's scan immunity under sequential scans (**44.56% hit ratio vs. 34.11% for LRU**) while avoiding doubly-linked list lock contention.
* **Metadata Correlation Window:** Implements Clock2Q+'s sliding correlation window ($W_{\text{corr}}$) to suppress premature promotion of short-lived intra-operation metadata bursts (e.g. vSAN directory and B-tree traversals).
* **Physical OS Block Buffer Engine (`os_engine/`):** Allocates real 4096-byte memory buffers, interacts with disk via direct POSIX/Win32 file descriptors (`os.open`, `os.lseek`, `os.read`, `os.write`), prioritizes clean-over-dirty evictions, and enforces durability via `os.fsync()`.
* **Dynamic Memory Pressure Elasticity:** Continuously monitors host RAM via `psutil`; automatically contracts buffer capacity by 25% under high memory pressure ($\ge 85\%$) and expands during idle phases ($\le 65\%$).
* **Industrial Trace Streaming:** Streams multi-gigabyte block traces from SNIA IOTTA (MSR Cambridge enterprise storage) and LibCacheSim formats with automated format detection.
* **Interactive Visualization:** Streamlit-powered dashboard (`streamlit_app.py`) for step-by-step queue replay, reference bit inspection, and live latency visualization.

---

## 2. Project File Structure

```text
Fast-CAR/
├── cache_simulator/                 Cache replacement policies & workload generators
│   ├── __init__.py                  Public package imports and policy exports
│   ├── base.py                      Abstract CachePolicy interface and telemetry
│   ├── car.py                       CAR policy with adaptive target p learning
│   ├── cart.py                      CART policy with S/L temporal filter bits
│   ├── clock2q.py                   Clock2Q+ policy with correlation window W_corr
│   ├── s3fifo.py                    S3-FIFO with Small, Main, and Ghost queues
│   ├── sieve.py                     SIEVE lazy-promotion single-queue FIFO eviction
│   ├── arc.py                       Adaptive Replacement Cache (ARC) baseline
│   ├── clock.py                     Second-Chance CLOCK baseline
│   ├── lru.py                       Least Recently Used (LRU) baseline
│   ├── workloads.py                 Synthetic workload generators (Zipf, Scan, Correlated)
│   └── traces.py                    SNIA IOTTA MSR Cambridge & LibCacheSim trace parsers
├── os_engine/                       Real OS page buffer cache & memory pressure
│   ├── __init__.py                  OS engine exports and PAGE_SIZE (4096 bytes)
│   ├── block_cache.py               Physical 4KB buffer cache, dirty tracking, and fsync
│   └── memory_pressure.py           Host OS RAM monitor & MemoryPressureAdapter (psutil)
├── tests/                           Comprehensive unit & integration test suites
│   ├── test_algorithms.py           Algorithm correctness, queue invariants (I1-I4), and scans
│   ├── test_os_engine.py            Physical block I/O, dirty writebacks, fsync, and traces
│   └── test_dashboard_simulation.py Dashboard helper and trace replay tests
├── results/                         Output folder for benchmark plots
│   ├── hit_ratio_comparison.png     Hit-ratio curves across workloads & capacities
│   ├── adaptation_parameter_p.png   CAR adaptive target p telemetry (FAST '04 Fig. 6)
│   └── concurrency_throughput.png   Multi-threaded throughput scaling (CAR vs. LRU)
├── run_simulation.py                Main comparative benchmark across 7 policies
├── run_concurrency_benchmark.py     Multi-threaded concurrency throughput benchmark
├── run_adaptation_analysis.py       CAR dynamic target p adaptation experiment
├── dashboard_simulation.py          Replay engine and trace parsing helpers
├── streamlit_app.py                 Interactive policy explorer and visualizer
├── generate_ieee_pdf.py             Headless compiler for IEEE Conference PDF
├── generate_pdf.py                  Headless compiler for Systems Whitepaper PDF
├── fast_car_ieee_paper.html         Two-column IEEE HTML print layout
├── fast_car_whitepaper.html         Systems whitepaper HTML print layout
├── Fast_CAR_IEEE_Conference_Paper.pdf Official 4-page IEEE Conference Paper
├── Fast_CAR_Technical_Whitepaper.pdf Official 5-page Technical Whitepaper
├── IEEE_RESEARCH_PAPER_FAST_CAR.md  Full Markdown text of IEEE research paper
├── FAST_CAR_TECHNICAL_WHITEPAPER.md Full Markdown text of technical whitepaper
├── PROJECT_TECHNICAL_REPORT.md      Detailed technical report
├── requirements.txt                 External Python dependencies
├── .gitignore                       Excludes build files, virtual environments, and caches
└── README.md                        Project guide and status documentation
```

---

## 3. Installation & Setup

Install Git and **Python 3.10** or later, then clone the repository:

```bash
git clone https://github.com/pranav-illendula/Fast-CAR.git
cd Fast-CAR
```

### Windows (PowerShell)
```powershell
# 1. Create virtual environment (if not already present):
python -m venv .venv

# 2. Activate virtual environment (if PowerShell execution policy allows):
.\.venv\Scripts\Activate.ps1

# 3. Upgrade pip and install dependencies:
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

> **Note on Windows:** If `py` is not recognized, use `python`. If PowerShell blocks script activation (`Activate.ps1`), you do not need to activate—simply invoke the virtual environment's interpreter directly:
> ```powershell
> .\.venv\Scripts\python.exe run_simulation.py
> .\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
> ```

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 4. Running Benchmarks & Experiments

### A. Run Full Test Suite
Verify algorithmic correctness, queue invariants ($I_1$–$I_4$), scan resistance, physical 4KB file persistence, and memory pressure resizing:
```bash
python -m unittest tests.test_algorithms tests.test_os_engine -v
```

### B. Main Policy Comparison Benchmark
Evaluates **LRU, CLOCK, ARC, CAR, CART, S3-FIFO, and Clock2Q+** across multiple capacities on:
* **Zipfian Workload:** Skewed power-law distribution ($\alpha = 0.9, N = 30,000$).
* **Scan-Polluted Workload:** Hot working set interrupted by sequential cold scans ($N = 16,500$).
* **Correlated Metadata References:** Clustered intra-operation access bursts ($N = 30,000$).

```bash
python run_simulation.py
```
*Generates console hit/miss comparison tables and updates `results/hit_ratio_comparison.png`.*

### C. Multi-Threaded Concurrency Benchmark
Measures lock contention and throughput scaling between `ConcurrentCAR` (atomic hit updates) and `ConcurrentLRU` (serialized mutex):
```bash
python run_concurrency_benchmark.py
```
*Outputs operations/sec across 1, 2, 4, and 8 threads and writes `results/concurrency_throughput.png`.*

### D. Dynamic Target Adaptation Analysis
Reproduces Figure 6 of the FAST '04 paper [4], showing CAR's target parameter $p$ dynamically adjusting between recency ($T_1$) and frequency ($T_2$) under abrupt workload phase shifts:
```bash
python run_adaptation_analysis.py
```
*Writes `results/adaptation_parameter_p.png`.*

### E. Launch Interactive Streamlit Dashboard
Explore queue internals, step-by-step replaying, ghost entries, and live Plotly charts:
```bash
streamlit run streamlit_app.py
```

### F. Recompile Publication PDFs
Re-render the publication-grade PDFs via headless Microsoft Edge:
```bash
python generate_ieee_pdf.py       # Rebuilds Fast_CAR_IEEE_Conference_Paper.pdf
python generate_pdf.py            # Rebuilds Fast_CAR_Technical_Whitepaper.pdf
```

---

## 5. Empirical Benchmark Results

### A. Hit Ratio Comparison Across Workloads

| Workload | Capacity ($C$) | LRU | CLOCK | ARC | CAR | CART | S3-FIFO | Clock2Q+ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Zipfian ($\alpha=0.9$)** | 32 | 95.99% | 96.20% | 96.58% | 96.71% | 96.76% | **96.84%** | 96.78% |
| **Zipfian ($\alpha=0.9$)** | 64 | 97.77% | 97.86% | 98.08% | **98.14%** | 98.13% | 98.11% | 98.06% |
| **Scan Pollution** | 64 | 21.46% | 21.53% | 23.04% | **23.30%** | 23.17% | 23.02% | 23.06% |
| **Scan Pollution** | 128 | 34.11% | 34.11% | **44.56%** | **44.56%** | **44.56%** | 43.62% | 43.10% |
| **Correlated Bursts** | 128 | 65.96% | 65.94% | **66.05%** | 65.97% | 66.03% | 65.94% | 65.61% |
| **Correlated Bursts** | 512 | 72.61% | 72.58% | 72.63% | 72.69% | **72.96%** | 72.63% | 71.75% |

* **Scan Immunity:** At $C=128$ (matching the hot working set), LRU collapses to **34.11%**, while CAR and ARC achieve **44.56%** (+10.45% absolute gain).
* **Correlation Isolation:** CART and Clock2Q+ effectively isolate transient metadata bursts, preserving main cache durability.

### B. Multi-Threaded Concurrency Throughput (ops/sec)

| Worker Threads | Concurrent LRU | Concurrent CAR | CAR Speedup Factor |
| :---: | :---: | :---: | :---: |
| **1 Thread** | 2,027,234 ops/s | 3,993,546 ops/s | **$1.97\times$** |
| **2 Threads** | 2,057,321 ops/s | 3,947,561 ops/s | **$1.92\times$** |
| **4 Threads** | 2,324,500 ops/s | 5,148,986 ops/s | **$2.22\times$** |
| **8 Threads** | 2,978,619 ops/s | 6,337,497 ops/s | **$2.13\times$** |

---

## 6. Mathematical Invariants Enforced

Fast-CAR maintains four strict invariants at all times during simulation:
1. **Resident Capacity Bound:** $|T_1| + |T_2| \le C$ (or $|\text{Small}| + |\text{Main}| \le C$)
2. **Recency History Bound:** $|T_1| + |B_1| \le C$
3. **Frequency History Bound:** $|T_2| + |B_2| \le 2C$
4. **Total Directory Quota:** $|T_1| + |T_2| + |B_1| + |B_2| \le 2C$
5. **Disjoint Partition Property:** $(T_1 \cup T_2) \cap (B_1 \cup B_2) = \emptyset$

---

## 7. Scope & Engineering Notes

* **Simulation vs. Physical Engine:** Pure cache policy benchmarking (`run_simulation.py`) operates over abstract page IDs for maximum throughput. In contrast, `OSBlockCache` allocates real 4KB byte buffers, tracks dirty states, and issues physical disk I/O with `os.fsync()`.
* **Locking Models:** The concurrency benchmark models the lock acquisition behavior of read-hit atomic bit testing versus global mutex serialization; it demonstrates multi-core scaling in Python without requiring kernel-level drivers.

---

## License

This project is licensed under the MIT License - see the repository root for details.
