"""Download model weights only; speech remains local after setup."""
from faster_whisper.utils import download_model
from voicedesk.audio import model_dir
if __name__=="__main__":
 path=model_dir().resolve();path.mkdir(parents=True,exist_ok=True)
 print("Downloading tiny.en ASR model files. No user audio is sent.")
 print(download_model("tiny.en",output_dir=str(path)))
