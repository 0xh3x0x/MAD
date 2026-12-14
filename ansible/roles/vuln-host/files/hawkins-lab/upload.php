<?php
// Hawkins Lab - Personnel Evidence Upload
// VULNERABILITY: Unrestricted File Upload
?>
<!DOCTYPE html>
<html>
<head>
    <title>HNL | Personnel Portal</title>
    <style>
        body { background: #1a2a3a; color: white; font-family: 'Times New Roman', serif; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .upload-box { background: #0a0c10; padding: 40px; border-top: 5px solid #8b0000; width: 400px; text-align: center; }
        input[type="file"] { margin: 20px 0; color: #8b0000; }
        .btn { background: #8b0000; color: white; border: none; padding: 10px 20px; cursor: pointer; text-transform: uppercase; font-weight: bold; }
    </style>
</head>
<body>
    <div class="upload-box">
        <img src="doe.png" width="80" alt="DOE Logo">
        <h3>Evidence Submission Portal</h3>
        <p style="font-size: 0.8rem; color: #666;">AUTHORIZED AGENTS ONLY</p>

        <form action="" method="post" enctype="multipart/form-data">
            <input type="file" name="evidence" id="evidence">
            <br>
            <input type="submit" value="Upload to Archive" name="submit" class="btn">
        </form>
        <?php
        if(isset($_POST['submit'])) {
            $target_dir = "uploads/";
            // Ensure directory exists
            if (!file_exists($target_dir)) { mkdir($target_dir, 0777, true); }

            $file_name = $_FILES["evidence"]["name"];
            $target_file = $target_dir . basename($file_name);

            // UNSAFE: No check for file extension (e.g., .php, .phtml)
            if (move_uploaded_file($_FILES["evidence"]["tmp_name"], $target_file)) {
                echo "<p style='color: #00ff00; margin-top: 20px;'>SUCCESS: File archived at /uploads/$file_name</p>";
            } else {
                echo "<p style='color: #ff0000; margin-top: 20px;'>ERROR: System rejection.</p>";
            }
        }
        ?>
    </div>
</body>
</html>