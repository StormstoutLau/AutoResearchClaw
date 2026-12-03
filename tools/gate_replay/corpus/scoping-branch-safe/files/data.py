def build_out(post, latent):
    out = post.copy()
    if post.size:
        alpha = 1.0
        mix = latent
        out = (1.0 - alpha) * post + alpha * mix
    return out


def transition(abrupt, test_len):
    if abrupt:
        transition_window = 1
    else:
        transition_window = max(3, int(0.15 * test_len))
    if transition_window <= 1:
        return 1.0
    return 0.0
