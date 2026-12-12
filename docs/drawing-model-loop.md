# Archived QuincyDraw experiments

Quincy Studio uses FLUX for new drawings. These commands document the local research workflow and existing QuincyDraw experiment artifacts. The drawing editor still supports manual corrections and **Uložiť PMD…** for robot drawings.

## Prepare and train a candidate

Create the base, validation, and test records from separately reviewed, license-eligible examples. `record` accepts one JSON review at a time into a local review directory. An example base record looks like this.

```json
{
  "id": "synthetic-cat-base-01",
  "class_key": "cat",
  "decision": "approved",
  "phase": "base",
  "split": "train",
  "origin": "synthetic",
  "source_ref": "synthetic:cat-base-01",
  "license": "CC0-1.0",
  "reviewed": true,
  "contains_personal_data": false,
  "strokes": [[[2, 12], [3, 13], [4, 12], [2, 12]]]
}
```

Use the `validation` and `test` splits for distinct held-out drawings. A candidate pretrains on reviewed base records and fine-tunes on reviewed training feedback. Supply a local QuincyDraw ONNX baseline with exactly the dataset classes and a local QuincyVision ONNX model that covers those classes. Use the currently active version as the baseline for later releases.

```bash
python -m quincy_studio.ai.model_loop record ./reviews ./review.json
python -m quincy_studio.ai.model_loop prepare ./reviews ./datasets/v1
python -m quincy_studio.ai.model_loop candidate ./registry v1 ./datasets/v1 \
  --baseline ./baseline.onnx --vision ./quincyvision.onnx
```

Inspect `registry/versions/v1/validation.json` for held-out training losses, drawing gate results, and QuincyVision comparisons. Use the registry commands to activate a passing candidate, check the current version’s model path, or restore the previously active model.

```bash
python -m quincy_studio.ai.model_loop promote ./registry v1
python -m quincy_studio.ai.model_loop active ./registry
python -m quincy_studio.ai.model_loop rollback ./registry
```

The operating system releases the registry lock when a writer exits, including
after a crash. If the process exits before replacing `active.json`, the last
published version remains active. Run `active` to see which version is in use
before retrying a promotion or rollback.

