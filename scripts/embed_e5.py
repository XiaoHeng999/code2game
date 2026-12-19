"""Local, CPU-only E5 worker. stdin is a list of prefixed texts, stdout is a matrix."""
import json
import sys


def main():
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(torch.get_num_threads(), 4))
    model_id = sys.argv[1] if len(sys.argv) > 1 else "intfloat/multilingual-e5-small"
    tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
    model = AutoModel.from_pretrained(model_id, local_files_only=True).eval()
    rows = json.load(sys.stdin)
    vectors = []
    with torch.inference_mode():
        for start in range(0, len(rows), 32):
            inputs = tokenizer(rows[start:start + 32], padding=True, truncation=True,
                               max_length=256, return_tensors="pt")
            features = model(**inputs).last_hidden_state
            mask = inputs.attention_mask.unsqueeze(-1)
            vectors.extend(((features * mask).sum(1) / mask.sum(1)).tolist())
    json.dump(vectors, sys.stdout)


if __name__ == "__main__":
    main()
