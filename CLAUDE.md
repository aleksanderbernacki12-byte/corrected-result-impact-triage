# Corrected Result Impact Triage

Det här repot är **enbart triage-projektet**: retrospektiv materialitetsbedömning av korrigerade laboratorieresultat. Backend i FastAPI (`backend/`), frontend i Next.js (`frontend/`, se även `frontend/AGENTS.md`), demodata i `sample_data/`. Specifikationen finns i [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) och status i [README.md](README.md) och `docs/GATE_*_REPORT.md`.

## Arbeta bara här

- Ändra bara filer i det här repot. Aegis Agentic Fabric och andra projekt har egna repon och egna sessioner.
- Kör `git status` och `git log --oneline -5` innan du ändrar något. Om det finns commits eller osparade ändringar du inte känner igen kommer de från en annan session: stanna och fråga användaren.
- En session per repo. Repo guard-kroken (`~/.claude/hooks/repo_guard.py`) nekar skrivningar om en annan levande session redan arbetar här. Kringgå den inte; säg till användaren.

## Sekretess

Metoden kan vara patenterbar och är inte utredd. Publicera, dela eller skicka inget som beskriver den (underlag, mejl, publika sidor) förrän användaren uttryckligen säger att patentfrågan är klar.
