import logging
import os
import io
from dotenv import load_dotenv
load_dotenv() 
from google.cloud import speech
from google.api_core import exceptions as gcp_exceptions
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes


logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

try:
    SPEECH_CLIENT = speech.SpeechClient()
    logger.info("Google SpeechClient initialized successfully.")
except Exception as e:
    logger.error(f"Failed to initialize Google SpeechClient: {e}. Check library installation and credentials.")
    SPEECH_CLIENT = None


def get_language_display_name(code: str) -> str:
    lang_map = {
        "en-US": "English (US)",
        "uk-UA": "Ukrainian (Ukraine)"
    }
    return lang_map.get(code, code)


def transcribe_and_detect_language(audio_bytes: bytes) -> str:
    if SPEECH_CLIENT is None:
        return (
            "Error: Speech-to-Text service is not available. "
            "Please check library installation and cloud authentication."
        )

    try:
        audio = speech.RecognitionAudio(content=audio_bytes)
        
        language_codes_to_try = [
            "en-US", "uk-UA"
        ]
        
        config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.OGG_OPUS,
            sample_rate_hertz=48000, 
            language_code="en-US",
            alternative_language_codes=language_codes_to_try,
            enable_automatic_punctuation=True,
        )
        
        response = SPEECH_CLIENT.recognize(config=config, audio=audio)

        if not response.results:
            return "Language: Undetected\n\nTranscription: No speech detected."

        result = response.results[0]
        
        detected_lang_code = result.language_code
        transcribed_text = result.alternatives[0].transcript
        
        detected_lang = get_language_display_name(detected_lang_code)

        return (
            f"Language: {detected_lang} ({detected_lang_code})\n\n"
            f"Transcription: {transcribed_text}"
        )

    except gcp_exceptions.PermissionDenied as e:
        logger.error(f"GCP Permission Denied Error: {e}")
        return (
            "Error: Cloud Speech API access denied. Ensure your Google Cloud project "
            "has the 'Cloud Speech-to-Text API' enabled and the service account is properly authorized."
        )
    except Exception as e:
        logger.error(f"Error during Speech-to-Text API call: {e}", exc_info=True)
        return (
            f"An unexpected error occurred during transcription: {type(e).__name__}. "
            "Check the console logs for details."
        )

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Sends a welcome message when the /start command is issued."""
    await update.message.reply_text(
        "Hello! I'm a Voice Transcription Bot using Google Cloud Speech-to-Text. "
        "Send me a voice message (the kind recorded directly in Telegram) and "
        "I will detect the language and transcribe it for you!"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Sends a help message when the /help command is issued."""
    await update.message.reply_text(
        "Just send a voice message (the kind recorded directly in Telegram) and I'll transcribe it.\n\n"
        "Note: Voice messages use OGG/Opus encoding, which this bot is configured to handle."
    )

async def handle_voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  
    if not update.message.voice:
        await update.message.reply_text("Please send a proper voice message.")
        return

    voice = update.message.voice
    
    await update.message.reply_text("⏳ Received voice message. Processing and transcribing via Google Cloud Speech-to-Text...")
    
    try:
        file_id = voice.file_id
        file_info = await context.bot.get_file(file_id)
        
        try:
            download_method = getattr(file_info, 'download_as_bytes', None)
            if callable(download_method):
                raw = await file_info.download_as_bytes()
            else:
                raw = await file_info.download_as_bytearray()

            audio_bytes = bytes(raw)
        except AttributeError:
            logger.warning("File object lacks direct download methods; using file_info.download() stream fallback.")
            bio = io.BytesIO()
            await file_info.download(out=bio)
            audio_bytes = bio.getvalue()
        
        logger.info(f"Downloaded audio file of size {len(audio_bytes)} bytes.")

        transcription_result = transcribe_and_detect_language(audio_bytes)

        response_text = f" **Transcription Complete**\n\n{transcription_result}"
        
        await update.message.reply_text(
            response_text,
            parse_mode='Markdown'
        )

    except Exception as e:
        logger.error(f"An error occurred in handle_voice_message: {e}", exc_info=True)
        await update.message.reply_text(
            "Sorry, an unexpected error occurred during processing. Please check the logs for details."
        )


def main() -> None:
    
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        logger.error("Error: TELEGRAM_BOT_TOKEN not found or is a placeholder in the .env file.")
        return

    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))

    application.add_handler(MessageHandler(filters.VOICE & ~filters.COMMAND, handle_voice_message))

    logger.info("Bot is running...")
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("Bot stopped by user.")
    except Exception as e:
        logger.error(f"An unexpected error occurred in the main process: {e}")

if __name__ == '__main__':
    main()