# Laptop setup

Use a personal laptop if you can. Company laptops often block installs, and policy may not allow this project on them.
Total download is roughly 1 GB. Run commands in **PowerShell** (Windows) or **Terminal** (Mac).

## 1. Unzip and open the folder
Unzip to a short path such as `C:\projects\` or your home folder, not OneDrive. Then:

    cd C:\projects\change-impact-investigator        (Windows)
    cd ~/change-impact-investigator                  (Mac)

## 2. Install uv, if you don't have it
Check with `uv --version`. If that fails:

    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"     (Windows)
    curl -LsSf https://astral.sh/uv/install.sh | sh                                        (Mac)

**Close the terminal, open a new one**, and go back to the folder. uv also installs Python, so you don't need to.

## 3. First check: see what is missing

    uv run --no-project python check_setup.py

It installs nothing for the project, never prints your keys, and shows a fix under every MISSING line.

## 4. Install what is missing

    uv venv --python 3.13
    uv pip install -r requirements.txt
    git clone https://github.com/healthchecks/healthchecks
    uv run --no-project python make_snapshots.py healthchecks snapshots

If Git itself is missing, install it first using the command the check shows you.

## 5. Add your model key

    copy .env.example .env       (Windows)
    cp .env.example .env         (Mac)

Open `.env`, pick one provider, remove the `# ` from its three lines and fill in the key and model name. Choose a model whose page says it supports **function calling** or **tool calling**. Never paste the key into a chat or commit the file.

## 6. Final check
Run step 3 again. You are done when the last line says **READY**.
