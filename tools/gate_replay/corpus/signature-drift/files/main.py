from models import Model, train_model


def main():
    cfg = object()
    ds = {"X": None}
    model = Model()
    train_model(model, ds, cfg)
    print("METRIC_DEF: primary_metric")


if __name__ == "__main__":
    main()
