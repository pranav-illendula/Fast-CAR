# Fast-CAR: Adaptive Multi-Queue Cache Replacement & OS Buffer Pool Engine

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![IEEE Paper](https://img.shields.io/badge/IEEE-Research%20Paper-green.svg)](Fast_CAR_IEEE_Conference_Paper.pdf)
[![Whitepaper](https://img.shields.io/badge/Whitepaper-5--Page%20Report-blueviolet.svg)](Fast_CAR_Technical_Whitepaper.pdf)

**Fast-CAR** is an extensible academic research testbed and physical operating system page buffer pool engine. It reproduces and extends the landmark FAST '04 **CAR (Clock with Adaptive Replacement)** and **CART (Temporal Filtering)** algorithms, and integrates modern advanced eviction algorithms including **Clock2Q+** (PVLDB 2026), **S3-FIFO** (SOSP 2023), and **SIEVE** (NSDI 2024), alongside classical **ARC**, **Second-Chance CLOCK**, and **LRU** baselines.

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

## 1. Supported Page Replacement Algorithms

Fast-CAR implements eight distinct replacement algorithms within a unified object-oriented interface (`CachePolicy`):

| Algorithm | Module | Mechanism & Queue Structure | Key Strengths |
| :--- | :--- | :--- | :--- |
| **CAR** | `cache_simulator/car.py` | Dual circular clocks ($T_1, T_2$), ghost histories ($B_1, B_2$), adaptive target $p$ | Scan resistance, dynamic self-tuning, $O(1)$ lock-free hit path |
| **CART** | `cache_simulator/cart.py` | CAR clocks with $S$ (short) and $L$ (long) temporal filter bits | Filters transient bursts from durable working sets |
| **Clock2Q+** | `cache_simulator/clock2q.py` | Small FIFO ($10\%$), Main Clock ($90\%$), Ghost ($50\%$), and correlation window $W_{\text{corr}}$ | Designed for VMware vSAN; suppresses intra-burst metadata promotions |
| **S3-FIFO** | `cache_simulator/s3fifo.py` | Small, Main, and Ghost FIFO queues with 2-bit frequency counters | Ultra-low overhead, robust scan resistance without complex sorting |
| **SIEVE** | `cache_simulator/sieve.py` | Single FIFO queue with lazy-promotion eviction hand | Minimalistic $O(1)$ eviction hand, zero ghost overhead |
| **ARC** | `cache_simulator/arc.py` | Dual LRU lists ($L_1, L_2$) and ghost histories ($B_1, B_2$) | Classic adaptive baseline; near-optimal hit ratios |
| **CLOCK** | `cache_simulator/clock.py` | Single circular buffer with second-chance reference bit | Classical low-metadata recency baseline |
| **LRU** | `cache_simulator/lru.py` | Doubly-linked list with MRU head reorganization on every hit | Industry-standard recency baseline |

---

## 2. Step-by-Step Project Replication Guide

Follow this guide to clone, set up, and replicate all experiments from scratch on **Windows, macOS, or Linux**.

### Step 1: Prerequisites
* **Git** installed ([git-scm.com](https://git-scm.com/))
* **Python 3.10** or later ([python.org](https://www.python.org/downloads/))

Verify your Python installation:
```bash
python --version   # Should report Python 3.10.x or higher
```

### Step 2: Clone the Repository
```bash
git clone https://github.com/pranav-illendula/Fast-CAR.git
cd Fast-CAR
```

### Step 3: Create Virtual Environment & Install `requirements.txt`

#### On Windows (PowerShell):
```powershell
# 1. Create virtual environment
python -m venv .venv

# 2. Activate virtual environment (if PowerShell execution policy permits)
.\.venv\Scripts\Activate.ps1

# 3. Upgrade pip and install all dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

> **Windows Troubleshooting:**
> * If `py` is not recognized, use `python`.
> * If PowerShell blocks script activation with an `Execution_Policy` error, you can either enable execution for the session:
>   ```powershell
>   Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
>   .\.venv\Scripts\Activate.ps1
>   ```
> * Or simply bypass activation and run commands directly via the virtual environment interpreter:
>   ```powershell
>   .\.venv\Scripts\python.exe run_simulation.py
>   ```

#### On macOS / Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

### Step 4: Run the Full Test Suite
Verify that all algorithms, invariants ($I_1$–$I_4$), second-chance promotions, ghost re-admissions, physical 4KB file persistence, and memory pressure elasticity pass:
```bash
python -m unittest tests.test_algorithms tests.test_os_engine -v
```
*(All 15+ test cases should report `OK`)*

---

### Step 5: Run the Main 7-Policy Benchmark
Compare **LRU, CLOCK, ARC, CAR, CART, S3-FIFO, and Clock2Q+** on:
1. **Zipfian Workload:** Power-law skew ($\alpha = 0.9, 30,000$ requests, capacities 32 to 1024).
2. **Scan Vulnerability Workload:** Hot working set ($W=128$) interrupted by sequential scans ($S=600$).
3. **Correlated Metadata Workload:** Bursts spanning related page clusters ($30,000$ requests).

```bash
python run_simulation.py
```
*Outputs hit/miss percentages to the terminal and writes comparative curves to `results/hit_ratio_comparison.png`.*

---

### Step 6: Run Concurrency & Dynamic Adaptation Experiments

#### A. Multi-Threaded Concurrency Benchmark
Quantifies the throughput speedup of CAR's lock-free atomic bit checks versus LRU's global mutex serialization across 1, 2, 4, and 8 threads:
```bash
python run_concurrency_benchmark.py
```
*Outputs ops/sec and speedup table, and updates `results/concurrency_throughput.png`.*

#### B. Dynamic Target Adaptation Analysis
Reproduces Figure 6 of the original FAST '04 paper [4], showing CAR's target parameter $p$ dynamically self-tuning between recency ($T_1$) and frequency ($T_2$) under abrupt phase shifts:
```bash
python run_adaptation_analysis.py
```
*Outputs adaptation telemetry and saves `results/adaptation_parameter_p.png`.*

---

### Step 7: Launch the Interactive Web Dashboard
Run the Streamlit-based **Cache Policy Playground** to visually inspect queue states, step through access streams, and analyze live latency:
```bash
python -m streamlit run streamlit_app.py
```
*Automatically opens in your browser at `http://localhost:8501`.*

---

### Step 8: Recompile Publication PDFs
To recompile the official academic publications using headless Microsoft Edge:
```bash
python generate_ieee_pdf.py       # Recompiles Fast_CAR_IEEE_Conference_Paper.pdf
python generate_pdf.py            # Recompiles Fast_CAR_Technical_Whitepaper.pdf
```

---

## 3. Programmatic Usage (Python API)

You can import and evaluate any policy directly in your own Python scripts:

### Example 1: Evaluating Cache Policies
```python
from cache_simulator import CARCache, Clock2QCache, S3FIFOCache, SIEVECache
from cache_simulator.workloads import zipfian_workload

# Generate a synthetic Zipfian trace
requests = zipfian_workload(num_requests=10000, num_pages=500, alpha=0.9, seed=42)

# Initialize any replacement policy with a given capacity
car = CARCache(capacity=64)
clock2q = Clock2QCache(capacity=64)
sieve = SIEVECache(capacity=64)

for page_id in requests:
    car.access(page_id)
    clock2q.access(page_id)
    sieve.access(page_id)

print(f"CAR Hit Ratio:     {car.hit_ratio:.2f}% (Hits: {car.hits}, Misses: {car.misses})")
print(f"Clock2Q+ Hit Ratio:{clock2q.hit_ratio:.2f}% (Hits: {clock2q.hits}, Misses: {clock2q.misses})")
print(f"SIEVE Hit Ratio:   {sieve.hit_ratio:.2f}% (Hits: {sieve.hits}, Misses: {sieve.misses})")
```

### Example 2: Physical 4KB OS Page Buffer Pool
```python
from os_engine import OSBlockCache, PAGE_SIZE

# Initialize a thread-safe 4KB page buffer pool backed by a physical disk file
with OSBlockCache("disk.img", capacity_pages=32, policy_name="Clock2Q+") as cache:
    # Write a 4KB block (marks frame dirty in RAM)
    payload = b"X" * PAGE_SIZE
    cache.write_block(block_id=0, data=payload)
    
    # Read block from memory or disk
    data = cache.read_block(block_id=0)
    assert data == payload

    # Telemetry
    stats = cache.telemetry()
    print(f"Resident Pages: {stats['resident_pages']}, Disk Writes: {stats['disk_writes']}, fsync: {stats['fsync_calls']}")
```

### Example 3: Streaming Industrial Storage Traces
```python
from cache_simulator.traces import stream_industrial_trace
from cache_simulator import CARCache

trace_lines = [
    "Timestamp,Hostname,DiskNumber,Type,Offset,Size,ResponseTime",
    "128166372002016582,usr,0,Read,8192,8192,15",
    "128166372002020000,usr,0,Write,16384,4096,22"
]

cache = CARCache(capacity=100)
for req in stream_industrial_trace(trace_lines, trace_format="msr"):
    cache.access(req.block_id)

print(f"Industrial Trace Hit Ratio: {cache.hit_ratio:.2f}%")
```

---

## 4. Empirical Benchmark Measurements

Exact empirical results obtained from `run_simulation.py` and `run_concurrency_benchmark.py`:

### A. Hit Ratio (%) Across Workloads and Cache Capacities

| Workload | Capacity ($C$) | LRU | CLOCK | ARC | CAR | CART | S3-FIFO | Clock2Q+ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Zipfian ($\alpha=0.9$)** | 32 | 95.99% | 96.20% | 96.58% | 96.71% | 96.76% | **96.84%** | 96.78% |
| **Zipfian ($\alpha=0.9$)** | 64 | 97.77% | 97.86% | 98.08% | **98.14%** | 98.13% | 98.11% | 98.06% |
| **Zipfian ($\alpha=0.9$)** | 128 | 98.67% | 98.75% | 98.83% | 98.83% | **98.84%** | 98.83% | 98.59% |
| **Scan Pollution** | 64 | 21.46% | 21.53% | 23.04% | **23.30%** | 23.17% | 23.02% | 23.06% |
| **Scan Pollution** | 128 | 34.11% | 34.11% | **44.56%** | **44.56%** | **44.56%** | 43.62% | 43.10% |
| **Scan Pollution** | 256 | 34.11% | 34.11% | **44.63%** | **44.63%** | **44.63%** | **44.63%** | 43.17% |
| **Correlated Bursts** | 128 | 65.96% | 65.94% | **66.05%** | 65.97% | 66.03% | 65.94% | 65.61% |
| **Correlated Bursts** | 512 | 72.61% | 72.58% | 72.63% | 72.69% | **72.96%** | 72.63% | 71.75% |

* **Scan Immunity:** At $C=128$ (matching the working set size), LRU collapses to **34.11%**, while CAR and ARC achieve **44.56%** (+10.45% absolute gain).
* **Correlation Isolation:** CART and Clock2Q+ effectively isolate transient metadata bursts, preserving main cache durability.

### B. Multi-Threaded Concurrency Throughput (Operations/Sec)

| Worker Threads | Concurrent LRU | Concurrent CAR | CAR Speedup Factor |
| :---: | :---: | :---: | :---: |
| **1 Thread** | 2,027,234 ops/s | 3,993,546 ops/s | **$1.97\times$** |
| **2 Threads** | 2,057,321 ops/s | 3,947,561 ops/s | **$1.92\times$** |
| **4 Threads** | 2,324,500 ops/s | 5,148,986 ops/s | **$2.22\times$** |
| **8 Threads** | 2,978,619 ops/s | 6,337,497 ops/s | **$2.13\times$** |

---

## 5. Mathematical Invariants & Verification

Fast-CAR rigorously maintains five core invariants at all times during simulation:
1. **Resident Capacity Bound:** $|T_1| + |T_2| \le C$ (or $|\text{Small}| + |\text{Main}| \le C$)
2. **Recency History Bound:** $|T_1| + |B_1| \le C$
3. **Frequency History Bound:** $|T_2| + |B_2| \le 2C$
4. **Total Directory Bound:** $|T_1| + |T_2| + |B_1| + |B_2| \le 2C$
5. **Disjoint Partition Property:** $(T_1 \cup T_2) \cap (B_1 \cup B_2) = \emptyset$

---

## 6. Project Architecture & File Directory

```text
Fast-CAR/
├── cache_simulator/                 Core replacement algorithms & trace readers
│   ├── base.py                      Abstract CachePolicy base class & statistics
│   ├── car.py                       CAR policy with adaptive target p learning
│   ├── cart.py                      CART policy with S/L temporal filter bits
│   ├── clock2q.py                   Clock2Q+ policy with correlation window W_corr
│   ├── s3fifo.py                    S3-FIFO with Small, Main, and Ghost queues
│   ├── sieve.py                     SIEVE lazy-promotion single-queue FIFO
│   ├── arc.py                       Adaptive Replacement Cache (ARC) baseline
│   ├── clock.py                     Second-Chance CLOCK baseline
│   ├── lru.py                       Least Recently Used (LRU) baseline
│   ├── workloads.py                 Zipfian, scan, and correlated workload generators
│   └── traces.py                    SNIA IOTTA MSR & LibCacheSim trace streaming
├── os_engine/                       Real OS block buffer cache & memory pressure
│   ├── block_cache.py               Physical 4KB buffer cache, dirty tracking, and fsync
│   └── memory_pressure.py           Host OS RAM monitor & MemoryPressureAdapter (psutil)
├── tests/                           Comprehensive unit & integration test suites
│   ├── test_algorithms.py           Algorithm correctness, queue invariants (I1-I4), and scans
│   ├── test_os_engine.py            Physical block I/O, dirty writebacks, fsync, and traces
│   └── test_dashboard_simulation.py Dashboard helper and trace replay tests
├── results/                         Output directory for generated plots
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
├── Fast_CAR_IEEE_Conference_Paper.pdf Official 4-page IEEE Conference Paper
├── Fast_CAR_Technical_Whitepaper.pdf Official 5-page Technical Whitepaper
├── IEEE_RESEARCH_PAPER_FAST_CAR.md  Full Markdown text of IEEE research paper
├── FAST_CAR_TECHNICAL_WHITEPAPER.md Full Markdown text of technical whitepaper
├── PROJECT_TECHNICAL_REPORT.md      Detailed technical report
├── requirements.txt                 External Python dependencies
└── README.md                        Complete replication guide and documentation
```

---

## License

This project is licensed under the MIT License - see the repository root for details.
