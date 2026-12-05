# ik_llama.cpp's llama-server for the Tesla P40 (Pascal, sm_61) on Atlas.
# CUDA 13 dropped Pascal, so this stays on 12.9 (driver 580 is the last branch for it).
ARG CUDA_DEVEL=nvidia/cuda:12.9.1-devel-ubuntu24.04@sha256:020bc241a628776338f4d4053fed4c38f6f7f3d7eb5919fecb8de313bb8ba47c
ARG CUDA_RUNTIME=nvidia/cuda:12.9.1-runtime-ubuntu24.04@sha256:1287141d283b8f06f45681b56a48a85791398c615888b1f96bfb9fc981392d98

FROM ${CUDA_DEVEL} AS build
# ikawrakow/ik_llama.cpp main, 2026-12-04, with Qwen4 support (PR 3083).
ARG IK_COMMIT=0ca5f15b31c296215f49ed1f48c98bb59b9382ef
RUN apt-get update && apt-get install -y --no-install-recommends git cmake ninja-build ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git init /src && cd /src \
    && git remote add origin https://github.com/ikawrakow/ik_llama.cpp.git \
    && git fetch --depth 1 origin "$IK_COMMIT" && git checkout FETCH_HEAD
WORKDIR /src
# Atlas: Xeon E5-2699 v3 (AVX2, FMA, F16C; no AVX-512) and the P40 (sm_61).
RUN cmake -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
        -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=61 \
        -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
        -DLLAMA_CURL=OFF -DGGML_CURL=OFF -DLLAMA_BUILD_TESTS=OFF \
    && cmake --build build --target llama-server \
    && strip build/bin/llama-server

FROM ${CUDA_RUNTIME}
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/build/bin/llama-server /usr/local/bin/llama-server
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/llama-server"]
