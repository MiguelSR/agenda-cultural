# Certificates are checked against the system's trust store (truststore; owner, 2026-12-10): some venue sites,
# Sala Riff's among them, send an incomplete chain that browsers and macOS complete and Python's own bundle
# doesn't ("unable to get local issuer certificate").
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass
