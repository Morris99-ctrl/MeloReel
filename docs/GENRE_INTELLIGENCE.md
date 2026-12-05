# Offline genre intelligence

MeloReel 0.5.1 provides optional, local, zero-shot music genre classification for tracks
that do not have an embedded genre tag.

## How it works

1. The scanner continues to treat embedded genre tags as the preferred source.
2. The user installs the optional inference dependencies and downloads the model once.
3. The application decodes up to three 10-second excerpts from each untagged track, normalising non-zero stream start timestamps to the audio timeline.
4. LAION CLAP compares the audio excerpts with descriptions of 28 broad music genres.
5. The mean similarity ranking is converted to relative scores. The strongest label and
   only sufficiently close secondary labels are saved.
6. Each saved label records `source=ml_clap`, the model ID, a relative confidence score,
   and the classification timestamp. The track stores its classification status/model.

The score is a softmax-normalised comparison among the candidate genre prompts. It is
**not a calibrated probability** that a genre is objectively correct. Music genres can
overlap, and performance can vary by subgenre, recording quality, remixes, live versions,
and music outside the model's training distribution.

## Optional setup on Windows

From the MeloReel project directory, with the virtual environment activated:

```powershell
python -m pip install -e ".[dev,genre-ai]"
```

This adds PyTorch, Transformers, PyAV and Hugging Face Hub. The torch and PyAV wheels are
available for CPython 3.14 on 64-bit Windows. Model installation is separate and optional.

Launch MeloReel, open **Music**, and choose **Download AI Model (~776 MB)**. The model
snapshot is pinned to a specific revision and stored under:

```text
%LOCALAPPDATA%\MeloReel\models\larger_clap_music\
```

The model download requires internet access once. After it is installed, classification
loads the model with `local_files_only=True` and decodes the media locally. No audio is
uploaded to a service.

## Model and licence

The model is `laion/larger_clap_music`, listed as Apache-2.0 on its Hugging Face model
page. The pinned revision is `a0b4534a14f58e20944452dff00a22a06ce629d1`. The published
checkpoint file is approximately 776 MB. Review the model card and licence again before
redistributing MeloReel or its model files.

## Safe classification policy

- Embedded genre tags are never overwritten by a model prediction.
- Automatic classification runs only for tracks with no embedded genre assignment.
- Re-scanning a file with changed metadata resets its ML classification status.
- Existing ML predictions and no-match results are skipped on later runs. A track previously
  marked unavailable is retried after it reappears in a successful library scan.
- Low-relative-confidence tracks are saved as `no_match`, not assigned an arbitrary genre.
- Per-track failures are recorded and do not abort the rest of the library batch.
- Source audio is read only; MeloReel never edits its tags or file contents.

## Current scope and limitations

The first AI release predicts broad music categories such as Afrobeats, Amapiano,
Dancehall, Hip-Hop, R&B, Reggae, Soul, Gospel, Pop, Rock, Jazz, House and Classical.
It does not yet provide a user-trained model, manual correction workflow, fine-grained
Discogs taxonomy, automatic artist recognition or an accuracy guarantee. The confidence
score is comparative, not calibrated. Human review and a labelled local test set are the
next quality improvements.
