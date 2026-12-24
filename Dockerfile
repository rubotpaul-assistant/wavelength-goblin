FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY wavelength_goblin ./wavelength_goblin
RUN pip install --no-cache-dir .
COPY gateway.py ./
ENV WORKSHOP_PRODUCT=wavelength \
    WORKSHOP_STATELESS=1 \
    WORKSHOP_COMMAND=/usr/local/bin/wavelength-goblin-mcp \
    WORKSHOP_READ_TOOLS=wavelength_get_catalog,wavelength_list_layers,wavelength_list_phases,wavelength_get_curriculum,wavelength_get_strategies,wavelength_list_check_ins,wavelength_list_own_strategies,wavelength_show_dashboard,wavelength_show_history
USER 65534:65534
CMD ["python3", "/app/gateway.py"]
