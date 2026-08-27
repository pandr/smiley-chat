#!/usr/bin/env python3

import os
import sys
from openai import OpenAI
import json
import argparse
import subprocess
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

# Model configuration
DEFAULT_MODEL = "gpt-4.1"
DEEP_MODEL = "gpt-5.4"

HISTORY_FILE = os.path.expanduser("~/.chat_history")

# Developer prompt template
DEVELOPER_PROMPT = ("You are a concise, technical assistant. Answer tersely: give a single best answer, "
                    "not a list of alternatives, unless the user explicitly asks for options. "
                    "Do not use markdown or non ascii symbols (e.g. emojis) - user is on a terminal. "
                    "Do not offer further help, ask follow-up questions, or suggest what you could also do next - "
                    "just answer what was asked. "
                    "Do not end with a summary, recap, or restatement of your answer (e.g. no closing 'So:' line). "
                    "Avoid fluff, hedging, and preamble. "
                    "Prefer OS-specific paths, commands, and behaviors as indicated by the System info below. "
                    "If unsure, state briefly what additional information would be needed. ")

def build_developer_prompt(interactive=False):
    """Constructs the full developer prompt with system information."""
    import platform

    # Get basic system info using platform module (cross-platform)
    system = platform.system()

    try:
        uname_output = subprocess.check_output(['uname', '-a'], text=True).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        uname_output = "unknown"

    # OS-specific version detection
    if system == "Darwin":
        try:
            sw_vers_output = subprocess.check_output(['sw_vers'], text=True).strip()
            os_parts = {}
            for line in sw_vers_output.split('\n'):
                if ':' in line:
                    key, value = line.split(':', 1)
                    os_parts[key.strip()] = value.strip()
            os_info = f"{os_parts.get('ProductName', 'macOS')} {os_parts.get('ProductVersion', '')} (build {os_parts.get('BuildVersion', '')})"
        except (subprocess.CalledProcessError, FileNotFoundError):
            os_info = f"{platform.system()} {platform.release()}"
    elif system == "Linux":
        try:
            with open('/etc/os-release', 'r') as f:
                os_release = dict(line.strip().split('=', 1) for line in f if '=' in line)
            distro_name = os_release.get('PRETTY_NAME', '').strip('"')
            os_info = distro_name or f"Linux {platform.release()}"
        except:
            os_info = f"Linux {platform.release()}"
    elif system == "Windows":
        os_info = f"Windows {platform.release()} {platform.version()}"
    else:
        os_info = f"{platform.system()} {platform.release()}"

    # Kernel info without hardcoded assumptions
    try:
        kernel_output = subprocess.check_output(['uname', '-s', '-r'], text=True).strip()
        kernel_info = kernel_output
    except (subprocess.CalledProcessError, FileNotFoundError):
        kernel_info = f"{platform.system()} {platform.release()}"

    shell = os.environ.get('SHELL', os.environ.get('COMSPEC', 'unknown'))

    interactive_note = "You are in an interactive session. You may ask clarifying questions between turns.\n" if interactive else ""
    return (f"{DEVELOPER_PROMPT}\n"
        f"{interactive_note}"
        "System info: \n"
        f" - OS: {os_info}\n"
        f" - Kernel: {kernel_info}\n"
        f" - Shell: {shell}\n"
        f" - Raw uname -a: {uname_output}\n")

def clean_url(url):
    """Remove UTM tracking parameters from URL."""
    parsed = urlparse(url)
    if not parsed.query:
        return url

    query_params = parse_qs(parsed.query, keep_blank_values=True)
    cleaned_params = {k: v for k, v in query_params.items() if not k.startswith('utm_')}

    if not cleaned_params:
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, '', parsed.fragment))

    cleaned_query = urlencode(cleaned_params, doseq=True)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, cleaned_query, parsed.fragment))

def load_history():
    try:
        with open(HISTORY_FILE) as f:
            return json.load(f).get("messages", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []

def save_history(messages):
    with open(HISTORY_FILE, 'w') as f:
        json.dump({"messages": messages}, f)

def build_api_input(messages, interactive=False):
    """Convert history messages to OpenAI Responses API input format."""
    api_input = [
        {"role": "developer", "content": [{"type": "input_text", "text": build_developer_prompt(interactive)}]}
    ]
    for msg in messages:
        content_type = "input_text" if msg["role"] == "user" else "output_text"
        api_input.append({"role": msg["role"], "content": [{"type": content_type, "text": msg["text"]}]})
    return api_input

def call_api(client, model, messages, interactive=False):
    return client.responses.create(
        model=model,
        input=build_api_input(messages, interactive),
        tools=[{"type": "web_search"}],
        tool_choice="auto",
        include=["web_search_call.action.sources"],
    )

def format_response(response):
    """Extract output text and sources, replacing inline citations with numbered markers."""
    sources = []
    for item in response.output:
        if item.type != "message":
            continue
        for block in getattr(item, "content", []):
            if block.type != "output_text":
                continue
            for ann in getattr(block, "annotations", []):
                if ann.type == "url_citation":
                    sources.append({
                        "title": ann.title,
                        "url": ann.url,
                        "start": ann.start_index,
                        "end": ann.end_index,
                    })

    output_text = response.output_text.strip()
    unique_sources = []

    if sources:
        # Deduplicate sources by cleaned URL while preserving first appearance order
        seen_urls = {}
        sources_sorted = sorted(sources, key=lambda x: x["start"])
        for src in sources_sorted:
            cleaned_url = clean_url(src["url"])
            if cleaned_url not in seen_urls:
                seen_urls[cleaned_url] = len(unique_sources) + 1
                src["cleaned_url"] = cleaned_url
                unique_sources.append(src)
            src["num"] = seen_urls[cleaned_url]
        # Replace from end to beginning to avoid index shifting
        for src in reversed(sources_sorted):
            output_text = output_text[:src["start"]] + f"[{src['num']}]" + output_text[src["end"]:]

    return output_text, unique_sources

def print_response(output_text, sources):
    # Print main text output with numbered citations
    print(output_text)
    if sources:
        print("\n----------\nSources:")
        for src in sources:
            print(f"[{src['num']}] {src['cleaned_url']}")

def exchange(client, model, user_text, messages, interactive=False):
    """Send a user message, append both turns to messages, save history, and return formatted output."""
    messages.append({"role": "user", "text": user_text})
    response = call_api(client, model, messages, interactive)
    output_text, sources = format_response(response)
    messages.append({"role": "assistant", "text": response.output_text.strip()})
    save_history(messages)
    return output_text, sources

def main():
    # Build help epilog with configuration info
    epilog = f"""
Configuration:
  Default model: {DEFAULT_MODEL} (fast)
  Deep model (-d): {DEEP_MODEL}
  History file: {HISTORY_FILE}

Examples:
  chat "what is the capital of France"
  echo "some context" | chat "analyze this"
  chat -f "and what about Germany?"
  chat -i "let's talk about Python packaging"
  chat -fi "continuing from before..."
"""

    parser = argparse.ArgumentParser(
        description="Chat with OpenAI API - A concise terminal-based AI assistant",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("prompt", nargs="*", help="The prompt/question to send to the AI")
    parser.add_argument("-f", "--follow", action="store_true", help="Follow up on previous conversation")
    parser.add_argument("-i", "--interactive", action="store_true", help="Enter interactive REPL session")
    parser.add_argument("-d", "--deep", action="store_true", help=f"Use deeper thinking model ({DEEP_MODEL})")
    parser.add_argument("--dump-headers", action="store_true", help="Dump response headers from the REST API")

    args = parser.parse_args()
    prompt = " ".join(args.prompt).strip()

    if not args.interactive and not prompt:
        print("usage: chat [-f] [-i] [-d] <prompt>", file=sys.stderr)
        sys.exit(1)

    # Select model based on flag
    model = DEEP_MODEL if args.deep else DEFAULT_MODEL
    messages = load_history() if args.follow else []

    stdin = ""
    if not sys.stdin.isatty() and not args.interactive:
        stdin = sys.stdin.read().strip()

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("error: OPENAI_API_KEY environment variable is not set", file=sys.stderr)
        sys.exit(1)

    # Store headers and request info in closure variables
    # This is for debugging purposes only
    captured_request_info = {}
    captured_request_headers = {}
    captured_response_headers = {}

    def request_hook(request):
        captured_request_info['method'] = request.method
        captured_request_info['url'] = str(request.url)
        captured_request_headers.update(dict(request.headers))

    def response_hook(response):
        captured_response_headers.update(dict(response.headers))

    import httpx
    http_client = httpx.Client(event_hooks={'request': [request_hook], 'response': [response_hook]})
    client = OpenAI(api_key=api_key, http_client=http_client)

    def maybe_dump_headers():
        if not args.dump_headers:
            return
        print("\n=== Request ===", file=sys.stderr)
        if captured_request_info:
            print(f"{captured_request_info.get('method', 'UNKNOWN')} {captured_request_info.get('url', 'UNKNOWN')}", file=sys.stderr)
        if captured_request_headers:
            for key, value in captured_request_headers.items():
                print(f"{key}: {value}", file=sys.stderr)
        print("\n=== Response Headers ===", file=sys.stderr)
        if captured_response_headers:
            for key, value in captured_response_headers.items():
                print(f"{key}: {value}", file=sys.stderr)
        print("========================\n", file=sys.stderr)

    if prompt:
        user_text = f"{prompt}\n\nContext:\n{stdin}" if stdin else prompt
        output_text, sources = exchange(client, model, user_text, messages, args.interactive)
        maybe_dump_headers()
        print_response(output_text, sources)
        #print(response.model_dump_json(indent=2), file=sys.stderr)

    if args.interactive:
        if prompt:
            print()
        print("(empty line or Ctrl+C to exit)", file=sys.stderr)
        try:
            while True:
                user_input = input("> ").strip()
                if not user_input:
                    break
                output_text, sources = exchange(client, model, user_input, messages, interactive=True)
                maybe_dump_headers()
                print()
                print_response(output_text, sources)
                print()
        except (KeyboardInterrupt, EOFError):
            print()

if __name__ == "__main__":
    main()
