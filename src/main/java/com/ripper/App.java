package com.ripper;

import javafx.application.Application;
import javafx.fxml.FXMLLoader;
import javafx.scene.Parent;
import javafx.scene.Scene;
import javafx.stage.Stage;

public class App extends Application {

    @Override
    public void start(Stage primaryStage) throws Exception {
        FXMLLoader loader = new FXMLLoader(getClass().getResource("/com/ripper/main_view.fxml"));
        Parent root = loader.load();
        
        primaryStage.setTitle("DVD & Blu-ray Auto Converter");
        primaryStage.setScene(new Scene(root, 760, 650));
        primaryStage.show();
    }

    public static void main(String[] args) {
        launch(args);
    }
}
