# Deployment Setup Guide

This document explains how to configure GitHub Actions for building and publishing the `greenrobin-stocks` package to your private PyPI repository.

## Required GitHub Secrets

Navigate to your repository settings → Secrets and variables → Actions, then add these secrets:

### Private PyPI Repository Configuration

| Secret Name | Description | Example |
|-------------|-------------|---------|
| `PRIVATE_PYPI_URL` | Your private PyPI repository URL | `https://pypi.yourcompany.com/simple/` |
| `PRIVATE_PYPI_USERNAME` | Username for your private PyPI repo | `your-username` |
| `PRIVATE_PYPI_PASSWORD` | Password/token for your private PyPI repo | `your-api-token` |

### Optional Secrets

| Secret Name | Description | Required |
|-------------|-------------|----------|
| `GITHUB_TOKEN` | Automatically provided by GitHub | ✅ Auto-generated |
| `CODECOV_TOKEN` | For code coverage reporting | ❌ Optional |

## Private PyPI Repository Examples

### 1. Nexus Repository Manager
```
PRIVATE_PYPI_URL=https://nexus.yourcompany.com/repository/pypi-internal/simple/
PRIVATE_PYPI_USERNAME=your-nexus-username  
PRIVATE_PYPI_PASSWORD=your-nexus-password
```

### 2. JFrog Artifactory
```
PRIVATE_PYPI_URL=https://yourcompany.jfrog.io/artifactory/api/pypi/pypi-local/simple/
PRIVATE_PYPI_USERNAME=your-artifactory-username
PRIVATE_PYPI_PASSWORD=your-artifactory-api-key
```

### 3. AWS CodeArtifact
```
PRIVATE_PYPI_URL=https://yourcompany-123456789012.d.codeartifact.us-east-1.amazonaws.com/pypi/your-repo/simple/
PRIVATE_PYPI_USERNAME=aws
PRIVATE_PYPI_PASSWORD=your-codeartifact-auth-token
```

### 4. Azure DevOps Artifacts
```
PRIVATE_PYPI_URL=https://pkgs.dev.azure.com/yourorg/_packaging/your-feed/pypi/simple/
PRIVATE_PYPI_USERNAME=your-azure-username
PRIVATE_PYPI_PASSWORD=your-personal-access-token
```

### 5. GitLab Package Registry
```
PRIVATE_PYPI_URL=https://gitlab.yourcompany.com/api/v4/projects/PROJECT_ID/packages/pypi/simple/
PRIVATE_PYPI_USERNAME=your-gitlab-username
PRIVATE_PYPI_PASSWORD=your-personal-access-token
```

## Workflow Triggers

The GitHub Action will run on:

- **Push to master/main**: Builds, tests, and publishes the package
- **Tagged releases** (v*): Same as above + creates GitHub release
- **Pull requests**: Runs tests only (no publishing)
- **Manual trigger**: Via GitHub UI (workflow_dispatch)

## Environment Setup

The workflow uses a `production` environment for publishing. To configure:

1. Go to Settings → Environments
2. Create an environment named `production`
3. Add protection rules (optional):
   - Require reviewers
   - Restrict to specific branches
   - Add deployment timeout

## Package Versioning

The workflow automatically detects the version from `setup.py`. To release a new version:

1. Update version in `setup.py`:
   ```python
   setup(name='greenrobin-stocks',
         version='3.4.1',  # Update this
         ...)
   ```

2. Commit and push changes

3. Create a git tag:
   ```bash
   git tag v3.4.1
   git push origin v3.4.1
   ```

4. The workflow will automatically build and publish

## Testing the Setup

1. **Test secrets configuration**:
   ```bash
   # Manual test of private PyPI upload
   pip install twine
   python setup.py sdist bdist_wheel
   twine upload --repository-url $PRIVATE_PYPI_URL \
     --username $PRIVATE_PYPI_USERNAME \
     --password $PRIVATE_PYPI_PASSWORD \
     dist/*
   ```

2. **Trigger a test build**:
   - Make a small change and push to master
   - Check Actions tab for build status
   - Verify package appears in your private repository

## Security Considerations

- ✅ All credentials are stored as GitHub secrets (encrypted)
- ✅ Secrets are only accessible to the `production` environment  
- ✅ Security scanning with Bandit and Safety
- ✅ Dependency vulnerability checks
- ✅ Code coverage reporting

## Troubleshooting

### Common Issues

1. **Authentication failed**: Check your private PyPI credentials
2. **Version already exists**: Increment version in setup.py
3. **Build fails**: Check Python version compatibility (3.9-3.12 supported)
4. **Tests fail**: Run tests locally first: `pytest tests/`

### Logs and Debugging

- Check the Actions tab for detailed build logs
- Security reports are uploaded as artifacts
- Coverage reports are sent to Codecov (if configured)

## Manual Package Installation

Users can install from your private repository:

```bash
# Configure pip to use your private repository
pip install --index-url https://your-private-pypi-url/simple/ greenrobin-stocks

# Or add to requirements.txt
echo "--index-url https://your-private-pypi-url/simple/" >> requirements.txt
echo "greenrobin-stocks==3.4.0" >> requirements.txt
```