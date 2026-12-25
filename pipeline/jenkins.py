"""Writes the Jenkinsfile from jobs.yaml, so that both can never say different things."""


def jenkinsfile(jobs):
    out = ["// Made by: python -m pipeline jenkins. Change jobs.yaml and not this file.",
           "pipeline {", "    agent { label 'radar-bench' }",
           "    options {", "        timestamps()", "        disableConcurrentBuilds()   // there is only one set of benches",
           "        buildDiscarder(logRotator(numToKeepStr: '60'))",
           f"        timeout(time: {sum(j.timeout * (j.repeat + 1) for j in jobs.jobs.values()) // 60 + 10}, unit: 'MINUTES')", "    }",
           f"    triggers {{ cron('{jobs.settings.nightly}') }}",
           "    parameters { string(name: 'SOFTWARE', defaultValue: '1.0', description: 'version of the radar software') }",
           "    stages {",
           "        stage('Prepare') {", "            steps {", "                sh 'python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt'",
           "                sh '.venv/bin/python -m pipeline check'", "            }", "        }",
           "        stage('Tests') {", "            steps {", "                script {",
           "                    def plan = currentBuild.getBuildCauses('hudson.triggers.TimerTrigger$TimerTriggerCause') ? 'nightly' : 'commit'",
           "                    withEnv([\"RADAR_VERSION=${params.SOFTWARE}\", \"PLAN=${plan}\"]) {   // no user text inside a shell command",
           "                        def code = sh(returnStatus: true, script: '.venv/bin/python -m pipeline run --plan \"$PLAN\" --software \"$RADAR_VERSION\"')",
           "                        if (code == 2) { unstable('Some tests were unstable or a value gets worse') }",
           "                        else if (code != 0) { error('Tests are red') }", "                    }", "                }", "            }", "        }", "    }",
           "    post {", "        always {", "            junit allowEmptyResults: true, testResults: 'reports/night/*.xml'",
           "            archiveArtifacts allowEmptyArchive: true, artifacts: 'reports/**'", "        }", "    }", "}"]
    return "\n".join(out) + "\n"
