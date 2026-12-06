# KIP v2.0.0 — Demonstration Guide

## 1. Local Startup (Windows PowerShell)
```powershell
# Terminal 1: Backend API
$env:PYTHONPATH="backend"; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Streamlit Frontend
.venv\Scripts\python.exe -m streamlit run frontend/app.py
```

## 2. 5-Minute Walkthrough
1. **Workspace Auth:** Provision or connect to a workspace using `X-KIP-Workspace-ID` and `X-KIP-Workspace-Token`.
2. **Multi-Format Upload:** Upload PDF, DOCX, CSV, XLSX, PPTX, or JSON documents.
3. **Standard Q&A:** Ask a factual question and inspect retrieved passages.
4. **Agentic Research:** Select `agentic_research` or `contradiction_analysis` in Agent Studio, run a task, and inspect the Evidence Ledger and Sanitized Execution Trace.
5. **Spreadsheet Analytics:** Upload `quarterly_revenue.csv` (`Q1=12, Q2=15, Q3=18, Q4=21`) and ask for total (`66`) and mean (`16.5`) revenue.
6. **Export:** Download the Markdown or JSON report.

