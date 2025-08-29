# Veeam Backup for Azure Session Dashboard

Azure Session Dash is a Python application for analyzing and visualizing Azure session data. It uses Streamlit for the web interface and supports interactive dashboards and reporting.

This is for proof of concept purposes only.

## Features
- Interactive dashboards with Streamlit
- Data analysis using Pandas and Plotly
- Models for protected VM reports and session logs
- Easy-to-use interface for Azure session data

## Installation

This project uses [uv](https://github.com/astral-sh/uv) for dependency management. Make sure you have `uv` installed. If not, you can install it with:

```zsh
pip install uv
```

Clone the repository and install dependencies:

```zsh
git clone https://github.com/shapedthought/azure_session_dash.git
cd azure_session_dash
uv pip sync requirements.lock.txt
```
Then active the virtual environment

Windows:
```powershell
.\venv\Scripts\activate.ps1
```

Mac / Linux:
```bash
source venv/bin/activate
```

## Usage

To run the dashboard:

```
streamlit run session_dash.py
```

## Project Structure
- `session_dash.py`: Main dashboard application
- `protected_vm_report_model.py`: Model for protected VM reports
- `session_model.py`: Model for session data
- `pyproject.toml`, `uv.lock`: Dependency management files

## License
MIT

## Contributing
Pull requests are welcome. For major changes, please open an issue first to discuss what you would like to change.
