# Veracust hybrid neural model deployment

## What changed

- The existing Supabase authentication, policy-acceptance checks, evaluation history,
  private deployment authorization, and enterprise billing router are retained.
- The existing DSP engine remains the decision authority.
- The ONNX Wav2Vec2 model is loaded as a separate neural shadow signal. Its output is
  included in the verification response under `neural_telemetry`, but it does not
  change the verdict until its class mapping and thresholds have been validated.
- The model is not committed to Git. This avoids publishing private model weights and
  avoids GitHub's ordinary file-size constraints.

## Model facts inspected from the supplied ONNX graph

- Input: `input_values`, float32, rank 2, dynamic batch and sequence dimensions.
- Output: `logits`, rank 2 with two classes.
- The graph is a Wav2Vec2-style model and is configured here for mono 16 kHz waveform input.

The graph does not identify which output class is synthetic, nor does it document the
training-time waveform normalization or validation thresholds. Do not guess these.

## Local Docker setup

1. Create a `models` directory beside `docker-compose.yml`.
2. Put the supplied file there, named `deepfake_model_int8.onnx`.
3. Copy `.env.example` to `.env` and configure the existing Supabase/control-plane
   settings as required by your deployment.
4. Set `ONNX_SYNTHETIC_CLASS_INDEX` to `0` or `1` only after checking the model's
   label mapping from its training/export configuration.
5. Set `ONNX_PREPROCESSING_CONFIRMED=true` only after confirming the training-time
   waveform preprocessing (including normalization) from the model's processor/config.
6. Run `docker compose up --build`.
7. Check `/health`. The neural model should report `ready_shadow_mode` only after the
   model, class mapping, and preprocessing confirmation are all available.

## Hosted deployment

Mount the model on a private persistent disk or private object-storage volume and set
`ONNX_MODEL_PATH` to its mounted path. Do not place the 95 MB model in a public
repository or a public static-assets bucket. Keep the disk read-only to the API process
where the platform supports it.

## Before enabling neural verdict fusion

Use a labelled validation set containing genuine and synthetic speech across multiple
speakers, languages, codecs, microphones, and recording conditions. Confirm:
- class index and output semantics;
- expected preprocessing and sample-rate requirements;
- false-positive and false-negative rates;
- calibration and operating thresholds;
- latency and memory under concurrent requests.

Until that evaluation is complete, neural output is telemetry only. A neural score is
not a calibrated probability of correctness.
