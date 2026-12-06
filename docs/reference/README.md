# Reference

Files that show how a part of the project is done elsewhere. Nothing here is run by
the project or by its tests.

## `helm-values-sample.yaml`

The project runs one replica of the engine. This file shows where the same engine
settings go on Kubernetes with two or more replicas: it is a values file for vLLM's
own Helm chart, [`vllm-stack`](https://github.com/vllm-project/production-stack), at
chart version 0.1.14. The chart runs the replicas behind its router, and the file
turns on scaling on the engine's waiting requests through KEDA.

It was not installed on a cluster. Two things were checked:

- The chart renders with the file:

  ```sh
  helm repo add vllm https://vllm-project.github.io/production-stack
  helm template sample vllm/vllm-stack --version 0.1.14 \
    -f docs/reference/helm-values-sample.yaml
  ```

  In the output, the engine's command holds every option of `serving/vllm.yaml` with
  the same value.
- `tests/test_helm_values_sample.py` compares the file with `serving/vllm.yaml`, so a
  change to one without the other fails the checks.

Before using it: the key's secret has to exist in the cluster, the cluster needs KEDA
and the Prometheus operator, and the scaling threshold in the file is a placeholder to
be set from measurements.
