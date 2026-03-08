# chat.py

A concise terminal-based AI assistant using OpenAI's API.

## Setup

### Linux/macOS

1. Set your OpenAI API key:

```bash
export OPENAI_API_KEY='sk-proj-XXXX'
```

2. Add a function to your `.bashrc` or `.zshrc`:

```bash
chat () {
~/bin/chat.py "$@"
}
```

(Adjust the path to wherever you've placed `chat.py`)

### Windows

1. Set your OpenAI API key (PowerShell):

```powershell
$env:OPENAI_API_KEY='sk-proj-XXXX'
```

To make it permanent, add to your PowerShell profile or set via System Properties > Environment Variables.

2. Create a PowerShell function (add to your PowerShell profile):

```powershell
function chat {
    python C:\path\to\chat.py $args
}
```

Or create a batch file `chat.bat` in a directory on your PATH:

```batch
@echo off
python C:\path\to\chat.py %*
```

(Adjust the path to wherever you've placed `chat.py`)

## Usage

```bash
chat "what is the capital of France"
echo "some context" | chat "analyze this"
chat -d "complex question requiring deeper thinking"
```

On Windows (PowerShell):
```powershell
chat "what is the capital of France"
"some context" | chat "analyze this"
chat -d "complex question requiring deeper thinking"
```

## Options

- `-d, --deep`: Use deeper thinking model (gpt-5-mini)
- `--dump-headers`: Show API request/response headers for debugging

Run `chat.py --help` for full details.
