"""P-241 A-3 replay patch: restore get_dataset return and fix readout shape."""

from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")

data = root / "data.py"
text = data.read_text(encoding="utf-8")
if "return {" not in text:
    text += "\n" + """    y_next = np.roll(X_shift[:, 0], -1)
    y_next[-1] = y_next[-2]
    return {
        "X": X_shift,
        "y_next": y_next,
        "vol_proxy": vol_shift,
        "changepoint": int(cp),
        "drift_label": drift_label,
        "train_mask": train_mask,
        "cal_mask": cal_mask,
        "test_mask": test_mask,
        "control_start": 0,
        "control_end": int(np.argmax(test_mask)) - 1,
    }
"""
    data.write_text(text, encoding="utf-8")
    print("data.py: return restored")
else:
    print("data.py: return already present")

models = root / "models.py"
src = models.read_text(encoding="utf-8")
old_forward = (
    '        pred = _matmul(z, self.readout_params["W"][None, :]) '
    '+ self.readout_params["b"][0, 0]\n'
    "        pred = pred[:, :, None]"
)
new_forward = (
    '        pred = _matmul(z, self.readout_params["W"][:, None]) '
    '+ self.readout_params["b"][0, 0]'
)
old_train = (
    'pred = _matmul(z, readout_params["W"][None, :]) '
    '+ readout_params["b"][0, 0]\n'
    "    return hidden, pred[:, :, None], cache, tau"
)
new_train = (
    'pred = _matmul(z, readout_params["W"][:, None]) '
    '+ readout_params["b"][0, 0]\n'
    "    return hidden, pred, cache, tau"
)
if old_forward in src:
    src = src.replace(old_forward, new_forward)
if old_train in src:
    src = src.replace(old_train, new_train)
if 'readout_params["W"][:, None]' not in src:
    raise SystemExit("readout matmul not fixed")
src = src.replace('self.readout_params["b"][0, 0]', 'self.readout_params["b"][0]')
src = src.replace('readout_params["b"][0, 0]', 'readout_params["b"][0]')
models.write_text(src, encoding="utf-8")
print("models.py: readout shape fixed")

monitors = root / "monitors.py"
msrc = monitors.read_text(encoding="utf-8")
old_gauss = (
    "        diff = x[:, None, :] - means[None, :, :]\n"
    "        var = np.maximum(covariances[None, :, :], 1e-8)\n"
    "        log_det = np.sum(np.log(2.0 * np.pi * var), axis=2)  # [K]\n"
    "        quad = np.sum((diff * diff) / var, axis=2)          # [N,K]\n"
    "        return -0.5 * (log_det[None, :] + quad)"
)
new_gauss = (
    "        diff = x[:, None, :] - means[None, :, :]\n"
    "        var = np.maximum(covariances, 1e-8)\n"
    "        log_det = np.sum(np.log(2.0 * np.pi * var), axis=1)  # [K]\n"
    "        quad = np.sum((diff * diff) / var[None, :, :], axis=2)  # [N,K]\n"
    "        return -0.5 * (log_det[None, :] + quad)"
)
if old_gauss in msrc:
    monitors.write_text(msrc.replace(old_gauss, new_gauss), encoding="utf-8")
    print("monitors.py: gaussian log-density fixed")
elif new_gauss in msrc:
    print("monitors.py: already fixed")
else:
    raise SystemExit("gaussian pattern not found")
