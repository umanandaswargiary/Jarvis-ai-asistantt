import platform
import queue
import re
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta

import pyttsx3
import speech_recognition as sr


recognizer = sr.Recognizer()
speaker = pyttsx3.init()
reminders = []
reminder_lock = threading.Lock()
reminder_notifications = queue.Queue()
stop_event = threading.Event()


def speak(text):
    print(f"Jarvis: {text}")
    speaker.say(text)
    speaker.runAndWait()


def listen(timeout=5, phrase_time_limit=8):
    """Listen once and return recognized text, or an empty string."""
    try:
        with sr.Microphone() as source:
            audio = recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_time_limit,
            )
        return recognizer.recognize_google(audio).lower().strip()
    except sr.WaitTimeoutError:
        return ""
    except sr.UnknownValueError:
        speak("Sorry, I didn't catch that.")
        return ""
    except sr.RequestError as exc:
        speak(f"Speech recognition is unavailable: {exc}")
        return ""
    except OSError:
        speak("I can't access a microphone. Check your microphone settings.")
        return ""


def confirmed(action):
    speak(f"Should I {action}? Say yes to confirm.")
    answer = listen(timeout=5, phrase_time_limit=4)
    return answer in {"yes", "yes please", "confirm", "do it"}


def reminder_worker():
    """Move due reminders to a queue; speech stays on the main thread."""
    while not stop_event.is_set():
        now = datetime.now()
        due = []

        with reminder_lock:
            remaining = []
            for reminder in reminders:
                if reminder["when"] <= now:
                    due.append(reminder)
                else:
                    remaining.append(reminder)
            reminders[:] = remaining

        for reminder in due:
            reminder_notifications.put(reminder["text"])

        time.sleep(1)


def add_reminder(command):
    match = re.search(
        r"\bin\s+(\d+)\s+(seconds?|minutes?|hours?)\b(?:\s+to\s+(.+))?",
        command,
    )
    if not match:
        speak("Try saying: remind me in 10 minutes to take a break.")
        return

    amount = int(match.group(1))
    unit = match.group(2).lower()
    task = (match.group(3) or "your reminder").strip()

    if unit.startswith("second"):
        delay = timedelta(seconds=amount)
    elif unit.startswith("minute"):
        delay = timedelta(minutes=amount)
    else:
        delay = timedelta(hours=amount)

    with reminder_lock:
        reminders.append({
            "when": datetime.now() + delay,
            "text": task,
        })

    speak(f"Okay. I'll remind you to {task} in {amount} {unit}.")


def app_commands():
    """A deliberately small allowlist. Add only apps you trust."""
    system = platform.system()

    if system == "Windows":
        return {
            "notepad": ["notepad.exe"],
            "calculator": ["calc.exe"],
        }
    if system == "Darwin":
        return {
            "textedit": ["open", "-a", "TextEdit"],
            "calculator": ["open", "-a", "Calculator"],
        }
    return {
        "text editor": ["gedit"],
        "calculator": ["gnome-calculator"],
    }


def open_app(app_name):
    allowed = app_commands()
    app_name = app_name.strip().lower()

    if app_name not in allowed:
        speak(
            "That app isn't in my allowlist. "
            f"Available apps are: {', '.join(allowed)}."
        )
        return

    if not confirmed(f"open {app_name}"):
        speak("Canceled.")
        return

    try:
        subprocess.Popen(allowed[app_name], shell=False)
        speak(f"Opening {app_name}.")
    except (OSError, FileNotFoundError) as exc:
        speak(f"I couldn't open {app_name}: {exc}")


def compose_whatsapp_message():
    speak("Enter the recipient's phone number in the terminal, including country code.")
    phone = input("Phone number (digits only, with country code): ").strip()
    phone = re.sub(r"\D", "", phone)

    if not phone:
        speak("No valid phone number was entered.")
        return

    speak("Please say the message.")
    message = listen(timeout=8, phrase_time_limit=20)
    if not message:
        speak("I didn't get a message. Canceled.")
        return

    speak(f"The message is: {message}. Should I open WhatsApp Web with this message?")
    if not confirmed("continue"):
        speak("Canceled.")
        return

    url = (
        f"https://wa.me/{phone}"
        f"?text={urllib.parse.quote(message)}"
    )
    webbrowser.open(url)
    speak("WhatsApp Web is opening. Review the message and send it there yourself.")


def handle_command(command):
    if not command:
        return

    print(f"You: {command}")

    if "remind me" in command or command.startswith("reminder"):
        add_reminder(command)
        return

    app_match = re.search(r"\bopen\s+(.+)", command)
    if app_match:
        open_app(app_match.group(1))
        return

    if "message" in command or "whatsapp" in command:
        compose_whatsapp_message()
        return

    if command in {"quit", "exit", "stop jarvis", "goodbye"}:
        speak("Goodbye.")
        stop_event.set()
        return

    speak("I can set reminders, open an allowlisted app, or prepare a WhatsApp message.")


def main():
    threading.Thread(target=reminder_worker, daemon=True).start()
    speak("Jarvis is ready. Say a command, or say quit to exit.")

    try:
        while not stop_event.is_set():
            # Announce reminders between voice commands.
            while not reminder_notifications.empty():
                task = reminder_notifications.get()
                speak(f"Reminder: {task}.")

            command = listen()
            handle_command(command)
    except KeyboardInterrupt:
        speak("Shutting down.")
    finally:
        stop_event.set()


if __name__ == "__main__":
    main()
