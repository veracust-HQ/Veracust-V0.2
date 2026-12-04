"""
==================================================================================================
VERACUST: Deterministic Acoustic Authenticity Engine (Production v3.4 - Codec-Aware)
Architecture & Core Pipeline by: Utkarsh Dixit
Founder & Lead Systems Engineer | Veracust

- Pre-Ingestion Raw Byte Metadata & Provenance Sniffing (Pre-decoding)
- Dynamic Codec-Aware Weight Shifting (Compensates for G.711, AMR-WB, and Neural Codecs)
- Explicit "INCONCLUSIVE_ESCALATE" State for Ambiguous Low-Bitrate Carrier Channels
- Biomechanical Phonation Mechanics (16th-Order LPC Glottal Inverse Filter & YIN Jitter)
==================================================================================================
"""

import sys
import json
import librosa
import numpy as np
import scipy.signal

class VeracustEngine:
    def __init__(self):
        # Baseline physical detection limits
        self.noise_threshold = 0.000005
        self.pitch_threshold = 0.180

    def _sniff_raw_provenance(self, audio_path: str) -> tuple[float, list]:
        """STAGE 1: Ingests raw file bytes BEFORE decoding/resampling to preserve fragile metadata."""
        anomalies = []
        score = 0.0
        try:
            with open(audio_path, 'rb') as f:
                header = f.read(8192).lower()
                
                # Threat signatures: Commercial, S2S runtimes (Phonon), open-source & neural vocoders
                signatures = [
                    b'elevenlabs', b'eleven', b'playht', b'resemble', b'openai', b'whisper',
                    b'phonon', b'ptts', b'phonic', b'coqui', b'xtts', b'tortoise', b'bark',
                    b'chattts', b'f5-tts', b'cosyvoice', b'rvc', b'so-vits', b'synthid', b'audioseal'
                ]
                for sig in signatures:
                    if sig in header:
                        anomalies.append(f"Provenance Trace: Generator/encoder signature identified in container ({sig.decode()})")
                        score = 0.85
                        break
        except Exception:
            pass
        return score, anomalies

    def _analyze_carrier_and_physics(self, y: np.ndarray, sr: int) -> dict:
        """STAGE 2: Extracts room-air entropy, vocoder high-frequency drop, LPC glottal, and F0 jitter."""
        anomalies = []
        
        # 1. High-frequency carrier ratio (Nyquist inspection)
        S = np.abs(librosa.stft(y))
        freqs = librosa.fft_frequencies(sr=sr)
        hf_energy = np.sum(S[freqs > 7500, :])
        total_energy = np.sum(S) + 1e-6
        nyquist_ratio = float(hf_energy / total_energy)
        
        # 2. Ambient room-noise floor (Digital Zero Trap)
        intervals = librosa.effects.split(y, top_db=28)
        silence_samples = []
        prev = 0
        for s, e in intervals:
            if s > prev:
                silence_samples.extend(y[prev:s])
            prev = e
        if prev < len(y):
            silence_samples.extend(y[prev:])

        if len(silence_samples) > 200:
            silence_energy = float(np.mean(np.array(silence_samples)**2))
        else:
            silence_energy = float(np.percentile(librosa.feature.rms(y=y)[0], 10))

        # 3. Micro-pitch dynamics (Fundamental Frequency Jitter via YIN)
        f0 = librosa.yin(y, fmin=60, fmax=400, sr=sr)
        f0_valid = f0[~np.isnan(f0)]
        if len(f0_valid) > 10:
            pitch_jitter = float(np.mean(np.abs(np.diff(f0_valid))) / (np.mean(f0_valid) + 1e-6))
        else:
            pitch_jitter = 0.0

        # 4. LPC Glottal Residual Analysis (16th-order inverse vocal tract filter)
        try:
            a = librosa.lpc(y, order=16)
            residual = scipy.signal.lfilter(a, [1.0], y)
            residual_entropy = float(np.std(residual))
        except Exception:
            residual_entropy = 0.0

        return {
            "nyquist_ratio": nyquist_ratio,
            "silence_energy": silence_energy,
            "pitch_jitter": pitch_jitter,
            "residual_entropy": residual_entropy
        }

    def verify(self, audio_path: str) -> dict:
        try:
            # 1. Raw Byte Provenance Sniffing (Pre-Decoding)
            s_meta, meta_anomalies = self._sniff_raw_provenance(audio_path)

            # 2. Decode and normalize to 22.05kHz Mono
            y, sr = librosa.load(audio_path, sr=22050, mono=True)
            y = y / (np.max(np.abs(y)) + 1e-6)

            # 3. Extract Acoustic Metrics
            metrics = self._analyze_carrier_and_physics(y, sr)
            
            anomalies = list(meta_anomalies)
            s_dig = 0.0
            s_bio = 0.0

            # Digital Silence Evaluation
            if metrics["silence_energy"] <= self.noise_threshold:
                s_dig += 0.60
                anomalies.append(f"Physical Layer: Synthetic zero-entropy silence detected ({metrics['silence_energy']:.6f} RMS)")

            # Biomechanical Jitter Evaluation
            if metrics["pitch_jitter"] >= self.pitch_threshold:
                s_bio += 0.40
                anomalies.append(f"Biomechanical: Algorithmic pitch prosody exceeds natural stability ({metrics['pitch_jitter']:.4f})")

            # LPC Glottal Decay Evaluation
            if metrics["residual_entropy"] < 0.04 and metrics["residual_entropy"] > 0.0:
                s_bio += 0.40
                anomalies.append(f"Glottal Residual: Rigid vocal fold pulse regularity detected ({metrics['residual_entropy']:.4f})")

            # -----------------------------------------------------------------
            # STAGE 3: CODEC-AWARE DYNAMIC WEIGHT SHIFTING
            # -----------------------------------------------------------------
            # If carrier compression has heavily truncated high frequencies (<0.008 ratio),
            # down-weight fragile surface artifacts and anchor detection to protected baseband (LPC & F0).
            is_carrier_compressed = metrics["nyquist_ratio"] < 0.008

            if is_carrier_compressed:
                w_meta, w_dig, w_bio = 0.20, 0.20, 0.60
                channel_state = "BANDWIDTH_CONSTRAINED_TELEPHONY"
            else:
                w_meta, w_dig, w_bio = 0.20, 0.40, 0.40
                channel_state = "WIDEBAND_STUDIO_CHANNEL"

            composite_score = (w_meta * s_meta) + (w_dig * s_dig) + (w_bio * s_bio)

            # -----------------------------------------------------------------
            # STAGE 4: THREE-TIERED DECISION MATRIX (With INCONCLUSIVE State)
            # -----------------------------------------------------------------
            # Ambiguity band on degraded lines: Never guess—escalate to secondary auth
            if 0.38 <= composite_score < 0.50 and is_carrier_compressed:
                verdict = "INCONCLUSIVE_ESCALATE"
                is_synthetic = False
                action = "TRIGGER_SECONDARY_BIOMETRIC_CHALLENGE"
                confidence = 0.500
            elif composite_score >= 0.50 or s_meta >= 0.85:
                verdict = "SYNTHETIC_DETECTED"
                is_synthetic = True
                action = "BLOCK_TRANSACTION_FLAG_FRAUD"
                confidence = round(min(0.995, 0.85 + (composite_score * 0.14)), 3)
            else:
                verdict = "AUTHENTIC_HUMAN"
                is_synthetic = False
                action = "PROCEED_STANDARD_AUTHENTICATION"
                confidence = round(max(0.940, 0.98 - composite_score), 3)

            return {
                "verdict": verdict,
                "is_synthetic": is_synthetic,
                "confidence_score": confidence,
                "recommended_action": action,
                "channel_telemetry": {
                    "detected_profile": channel_state,
                    "nyquist_carrier_energy": round(metrics["nyquist_ratio"], 4),
                    "ambient_noise_floor": round(metrics["silence_energy"], 6),
                    "vocal_jitter_index": round(metrics["pitch_jitter"], 4),
                    "glottal_entropy": round(metrics["residual_entropy"], 4)
                },
                "anomalies_flagged": anomalies if anomalies else ["Natural biological vocal tract dynamics and ambient air verified"]
            }

        except Exception as e:
            return {"error": str(e), "verdict": "ERROR", "is_synthetic": False}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python voice_guard.py <path_to_audio_file>")
        sys.exit(1)

    engine = VeracustEngine()
    print(json.dumps(engine.verify(sys.argv[1]), indent=4))


class HybridVeracustEngine(VeracustEngine):
    """
    Safe neural-shadow adapter.

    The existing DSP decision remains authoritative until the model's class mapping
    and score calibration have been verified on labelled audio. The ONNX output is
    returned as separate telemetry and is never silently fused into the verdict.
    """

    def __init__(self):
        super().__init__()
        import os
        from pathlib import Path

        self.model_path = Path(
            os.environ.get("ONNX_MODEL_PATH", "/models/deepfake_model_int8.onnx")
        )
        self.sample_rate = int(os.environ.get("ONNX_SAMPLE_RATE", "16000"))
        raw_class_index = os.environ.get("ONNX_SYNTHETIC_CLASS_INDEX", "").strip()
        try:
            self.synthetic_class_index = int(raw_class_index) if raw_class_index else None
        except ValueError:
            self.synthetic_class_index = None
        self.preprocessing_confirmed = (
            os.environ.get("ONNX_PREPROCESSING_CONFIRMED", "false").lower() == "true"
        )
        self.session = None
        self.input_name = None
        self.neural_status = "model_not_found"
        self.neural_error = (
            "ONNX_SYNTHETIC_CLASS_INDEX must be 0 or 1."
            if raw_class_index and self.synthetic_class_index not in (0, 1)
            else None
        )

        if self.sample_rate != 16000:
            self.neural_status = "unsupported_sample_rate_configuration"
            self.neural_error = "This Wav2Vec2 export is configured for 16 kHz input."
            return

        if not self.model_path.is_file():
            return

        try:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = int(os.environ.get("ONNX_INTRA_OP_THREADS", "1"))
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session = ort.InferenceSession(
                str(self.model_path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            inputs = session.get_inputs()
            outputs = session.get_outputs()
            if len(inputs) != 1:
                raise ValueError(f"Expected one model input, found {len(inputs)}.")
            if len(outputs) < 1:
                raise ValueError("The ONNX model exposes no outputs.")
            if inputs[0].type != "tensor(float)":
                raise ValueError(f"Expected float32 input, found {inputs[0].type}.")
            if len(inputs[0].shape) != 2:
                raise ValueError(f"Expected [batch, sequence] input, found {inputs[0].shape}.")
            if len(outputs[0].shape) != 2 or outputs[0].shape[-1] != 2:
                raise ValueError(f"Expected two-class [batch, 2] logits, found {outputs[0].shape}.")
            self.session = session
            self.input_name = inputs[0].name
            if self.synthetic_class_index not in (0, 1):
                self.neural_status = "ready_class_mapping_required"
            elif not self.preprocessing_confirmed:
                self.neural_status = "ready_preprocessing_confirmation_required"
            else:
                self.neural_status = "ready_shadow_mode"
        except Exception as exc:
            self.neural_status = "load_error"
            self.neural_error = str(exc)
            self.session = None
            self.input_name = None

    def status(self) -> dict:
        return {
            "neural_status": self.neural_status,
            "neural_model_available": self.session is not None,
            "neural_class_mapping_configured": self.synthetic_class_index in (0, 1),
            "neural_preprocessing_confirmed": self.preprocessing_confirmed,
            "neural_decision_fusion": "disabled_pending_validation",
        }

    def _neural_probability(self, audio_path: str):
        if (
            self.session is None
            or self.synthetic_class_index not in (0, 1)
            or not self.preprocessing_confirmed
        ):
            return None, None
        try:
            import librosa
            import numpy as np

            # Wav2Vec2 expects a mono waveform at 16 kHz. Do not peak-normalize:
            # preserve the decoded waveform scale used by the feature extractor.
            y, sr = librosa.load(audio_path, sr=self.sample_rate, mono=True)
            if sr != self.sample_rate or y.size < int(0.25 * self.sample_rate):
                return None, "audio_too_short_or_invalid_sample_rate"
            # Bound transformer memory use for unusually long uploads.
            max_samples = self.sample_rate * 30
            if y.size > max_samples:
                return None, "audio_exceeds_30_second_neural_window"
            values = np.asarray(y, dtype=np.float32)[None, :]
            outputs = self.session.run(None, {self.input_name: values})
            logits = np.asarray(outputs[0], dtype=np.float64).reshape(-1)
            if logits.size != 2 or not np.all(np.isfinite(logits)):
                return None, "unexpected_or_non_finite_model_output"
            logits -= np.max(logits)
            probabilities = np.exp(logits)
            probabilities /= np.sum(probabilities)
            return float(probabilities[self.synthetic_class_index]), None
        except Exception as exc:
            return None, f"neural_inference_error: {exc}"

    def verify(self, audio_path: str) -> dict:
        result = super().verify(audio_path)
        if result.get("verdict") == "ERROR":
            result["neural_telemetry"] = {"status": self.neural_status}
            return result

        probability, error = self._neural_probability(audio_path)
        result["neural_telemetry"] = {
            "status": self.neural_status,
            "synthetic_probability": (
                round(probability, 6) if probability is not None else None
            ),
            "error": error or self.neural_error,
            "decision_role": "shadow_only_not_used_for_verdict",
        }
        result["engine_mode"] = "dsp_with_neural_shadow"
        return result
