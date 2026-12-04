from sentence_transformers import SentenceTransformer

MODEL_ID = "BAAI/bge-large-en-v1.5"
LOCAL_PATH = "./models/bge-large-en-v1.5"

print("Downloading model...")

model = SentenceTransformer(
    MODEL_ID,
    device="cpu"
)

model.save_pretrained(LOCAL_PATH)

print(f"Model saved at: {LOCAL_PATH}")