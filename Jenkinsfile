pipeline {
    agent any

    stages {
        stage('Checkout Code') {
            steps {
                checkout scm
            }
        }

        stage('Build Docker Image') {
            steps {
                sh 'docker build -t deskflow-itsm:latest .'
            }
        }

        stage('Deploy Container') {
            steps {
                sh '''
                docker stop deskflow-app || true
                docker rm deskflow-app || true
                docker run -d --name deskflow-app -p 8000:8000 --restart always deskflow-itsm:latest
                '''
            }
        }
    }

    post {
        always {
            sh 'docker image prune -f'
        }
    }
}