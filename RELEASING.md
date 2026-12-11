# Releasing the klyziopay Python package

- Repository: https://github.com/webarttechnology/klyziopay-python
- **Staging** (rehearsal): [TestPyPI](https://test.pypi.org/project/klyziopay/), versions `X.Y.ZrcN`, **staging TestPyPI account**
- **Production**: [PyPI](https://pypi.org/project/klyziopay/), versions `X.Y.Z`, **production PyPI account**

TestPyPI is PyPI's own separate test site, with its own accounts and its own copy of every name, so the package name
`klyziopay` stays the same in both. Nothing is moved: production gets a fresh upload of the commit that passed staging.

## Release tools (once per machine)
```bash
python -m venv .venv-release
.venv-release/Scripts/activate              # macOS/Linux: source .venv-release/bin/activate
python -m pip install build twine
```
`.venv-release/` is in `.gitignore`.

## Stage 1: staging (TestPyPI)

### One-time setup
Register at https://test.pypi.org/account/register/, turn on two-factor authentication, and create an API token (Account settings → API tokens, scope "Entire account").

### Publish a staging version
1. Set the rc version in **both** `pyproject.toml` (`version = "0.1.0rc1"`) and `src/klyziopay/_version.py` (`__version__ = "0.1.0rc1"`). Don't commit this change.
2. Test, build, check, upload. When asked, the username is `__token__` and the password is the TestPyPI token.
   In PowerShell, run the first line as `$env:PYTHONPATH="src"; python -m unittest discover -s tests -t .`
   ```bash
   PYTHONPATH=src python -m unittest discover -s tests -t .
   python -c "import shutil; shutil.rmtree('dist', ignore_errors=True)"
   python -m build
   python -m twine check --strict dist/*
   python -m twine upload --repository testpypi dist/*
   git checkout -- pyproject.toml src/klyziopay/_version.py     # back to 0.1.0
   ```
3. Each fix: commit and push it, then upload the next number (`0.1.0rc2`, …). TestPyPI also refuses a file name twice.

### Test the staging version
In a new, empty virtual environment:
```bash
pip install --index-url https://test.pypi.org/simple/ klyziopay==0.1.0rc1
python -c "import klyziopay; print(klyziopay.__version__)"     # 0.1.0rc1
```
Then create a test payment with a `kp_test_sk_…` key and the staging API address as `base_url`.

## Stage 2: production (PyPI)

### One-time setup
1. Register a **separate** account at https://pypi.org/account/register/ with the company mailbox, turn on two-factor authentication, and create an API token with scope "Entire account" (the project doesn't exist yet).
2. Make the GitHub repository public, because the PyPI page links to it.

### Publish the production version
1. Set the release date in `CHANGELOG.md` and remove "Not published to PyPI yet". Commit and push.
2. Tag: `git tag -a v0.1.0 -m "klyziopay 0.1.0" && git push origin v0.1.0`
3. Build from the clean `0.1.0` files and upload with the **PyPI** token:
   ```bash
   git status                                  # clean, version 0.1.0 in both files
   python -c "import shutil; shutil.rmtree('dist', ignore_errors=True)"
   python -m build
   python -m twine check --strict dist/*
   python -m twine upload dist/*
   ```
4. Straight after: create a token scoped to the `klyziopay` project and delete the account-wide one.
5. Check https://pypi.org/project/klyziopay/, then `pip install klyziopay` in an empty virtual environment.

## Later releases
1. Update `version` in `pyproject.toml` **and** `__version__` in `src/klyziopay/_version.py`, add the CHANGELOG entry, commit and push.
2. Staging: temporarily set `X.Y.Zrc1`, upload to TestPyPI as above, restore, test.
3. Production: tag `vX.Y.Z`, build, `twine upload dist/*`.

If a production release is wrong, "yank" it on PyPI and release a new version. A file name can never be uploaded again.
