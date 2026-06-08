PROFILE ?= bedrock-reviewer
REGION ?= eu-west-3
STACK ?= bedrock-product-type-reviewer
PYTHON ?= python3
URL ?=
ARGS ?=

FUNCTION_URL_QUERY := Stacks[0].Outputs[?OutputKey=='FunctionUrl'].OutputValue
INVOKER_ROLE_QUERY := Stacks[0].Outputs[?OutputKey=='FunctionUrlInvokerRoleArn'].OutputValue

.PHONY: help sso-login whoami install-dev test validate build deploy outputs function-url invoker-role invoke

help:
	@printf '%s\n' \
		'Targets:' \
		'  make sso-login      Open AWS SSO login for PROFILE' \
		'  make whoami         Show active AWS caller identity' \
		'  make install-dev    Install local development dependencies' \
		'  make test           Run unit tests' \
		'  make validate       Validate the SAM template with lint' \
		'  make build          Build the SAM application' \
		'  make deploy         Deploy the SAM stack' \
		'  make outputs        Show CloudFormation stack outputs' \
		'  make function-url   Print the deployed Lambda Function URL' \
		'  make invoker-role   Print the Function URL invoker role ARN' \
		'  make invoke         Invoke the deployed Function URL' \
		'' \
		'Variables:' \
		'  PROFILE=bedrock-reviewer REGION=eu-west-3 STACK=bedrock-product-type-reviewer' \
		'  URL=https://...     Override Function URL for make invoke' \
		'  ARGS="..."         Extra args for scripts/invoke_function_url.py'

sso-login:
	aws sso login --profile "$(PROFILE)"

whoami:
	aws sts get-caller-identity --profile "$(PROFILE)" --region "$(REGION)"

install-dev:
	$(PYTHON) -m pip install -r requirements-dev.txt

test:
	$(PYTHON) -m pytest -q

validate:
	sam validate --lint --region "$(REGION)"

build:
	sam build

deploy:
	sam deploy --profile "$(PROFILE)"

outputs:
	aws cloudformation describe-stacks \
		--stack-name "$(STACK)" \
		--region "$(REGION)" \
		--profile "$(PROFILE)" \
		--query "Stacks[0].Outputs" \
		--output table

function-url:
	@aws cloudformation describe-stacks \
		--stack-name "$(STACK)" \
		--region "$(REGION)" \
		--profile "$(PROFILE)" \
		--query "$(FUNCTION_URL_QUERY)" \
		--output text

invoker-role:
	@aws cloudformation describe-stacks \
		--stack-name "$(STACK)" \
		--region "$(REGION)" \
		--profile "$(PROFILE)" \
		--query "$(INVOKER_ROLE_QUERY)" \
		--output text

invoke:
	@url="$(URL)"; \
	if [ -z "$$url" ]; then \
		url="$$(aws cloudformation describe-stacks \
			--stack-name "$(STACK)" \
			--region "$(REGION)" \
			--profile "$(PROFILE)" \
			--query "$(FUNCTION_URL_QUERY)" \
			--output text)"; \
	fi; \
	$(PYTHON) scripts/invoke_function_url.py "$$url" \
		--profile "$(PROFILE)" \
		--region "$(REGION)" \
		$(ARGS)
